"""Optional local/CI loopback browser capture CLI for SerpWeft deployment evidence."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import unquote, urljoin, urlsplit

from gsc_page import inspect_markup

SCHEMA_VERSION = 1
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
CREDENTIAL_HEADERS = frozenset({"authorization", "proxy-authorization", "cookie"})
ALLOWED_RESPONSE_HEADERS = frozenset(
    {
        "content-type",
        "content-length",
        "location",
        "x-robots-tag",
        "link",
        "cache-control",
        "vary",
        "content-language",
        "x-content-type-options",
        "etag",
        "last-modified",
    }
)
ALLOWED_DEPLOYMENT_KEYS = frozenset({"status", "location", "robots", "html"})
ALLOWED_IMPORT_BUNDLE_KEYS = frozenset(
    {"schema_version", "origin", "device", "captured_at", "pages"}
)
ALLOWED_IMPORT_PAGE_KEYS = frozenset(
    {
        "path",
        "state",
        "error_code",
        "captured_at",
        "status",
        "location",
        "headers",
        "redirect_chain",
        "first_html",
        "dom",
        "console",
        "network",
    }
)
ALLOWED_IMPORT_HOP_KEYS = frozenset(
    {"path", "status", "location", "headers", "had_query", "had_fragment"}
)
ALLOWED_CONSOLE_KEYS = frozenset({"error_count", "warning_count", "page_error_count"})
ALLOWED_NETWORK_KEYS = frozenset(
    {
        "failed_count",
        "http_error_count",
        "blocked_external_count",
        "blocked_credentials_count",
        "blocked_redirect_limit_count",
        "request_limit_count",
    }
)
SAFE_ERROR_CODES = frozenset(
    {
        "navigation_timeout",
        "navigation_error",
        "no_response",
        "external_redirect_blocked",
        "redirect_loop",
        "redirect_limit",
        "invalid_redirect_location",
        "non_html_content_type",
        "html_too_large",
        "capture_limit_exceeded",
        "screenshot_failed",
        "screenshot_too_large",
        "blocked_credentials",
        "import_failed_state",
        "context_error",
        "route_change_during_settle",
    }
)

DEVICES: dict[str, dict[str, object]] = {
    "desktop": {
        "viewport": {"width": 1280, "height": 720},
        "is_mobile": False,
        "has_touch": False,
        "device_scale_factor": 1,
    },
    "mobile": {
        "viewport": {"width": 390, "height": 844},
        "is_mobile": True,
        "has_touch": True,
        "device_scale_factor": 2,
    },
}

DEFAULT_MAX_PAGES = 25
HARD_MAX_PAGES = 100
DEFAULT_TIMEOUT_MS = 10_000
HARD_MIN_TIMEOUT_MS = 500
HARD_MAX_TIMEOUT_MS = 60_000
DEFAULT_TOTAL_TIMEOUT_S = 120
HARD_MAX_TOTAL_TIMEOUT_S = 600
DEFAULT_MAX_HTML_BYTES = 2_000_000
HARD_MAX_HTML_BYTES = 5_000_000
DEFAULT_MAX_TOTAL_BYTES = 20_000_000
HARD_MAX_TOTAL_BYTES = 40_000_000
DEFAULT_MAX_REDIRECTS = 10
HARD_MAX_REDIRECTS = 20
DEFAULT_MAX_REQUESTS_PER_PAGE = 200
HARD_MAX_REQUESTS_PER_PAGE = 500
DEFAULT_MAX_SCREENSHOT_BYTES = 5_000_000
HARD_MAX_SCREENSHOT_BYTES = 10_000_000
MAX_HEADER_VALUE_LEN = 512
MAX_IMPORT_BYTES = 45_000_000
MAX_PATHS_FILE_BYTES = 1_000_000
MAX_COUNTER_VALUE = 1_000_000


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _validate_timestamp(value: object) -> str:
    if not isinstance(value, str) or not value or len(value) > 64:
        raise ValueError("Invalid timestamp")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        raise ValueError("Timestamp must include timezone")
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _sha256_hex(data: str | bytes) -> str:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()


def _is_valid_status(status: object) -> bool:
    return type(status) is int and 100 <= status <= 599


def _is_bounded_nonneg_int(value: object, minimum: int, maximum: int) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _validate_limits(
    *,
    timeout_ms: int,
    total_timeout_s: int,
    max_pages: int,
    max_redirects: int,
    max_html_bytes: int,
    max_total_bytes: int,
    max_requests_per_page: int,
    max_screenshot_bytes: int,
) -> dict[str, int]:
    checks = [
        ("timeout_ms", timeout_ms, HARD_MIN_TIMEOUT_MS, HARD_MAX_TIMEOUT_MS),
        ("total_timeout_s", total_timeout_s, 1, HARD_MAX_TOTAL_TIMEOUT_S),
        ("max_pages", max_pages, 1, HARD_MAX_PAGES),
        ("max_redirects", max_redirects, 0, HARD_MAX_REDIRECTS),
        ("max_html_bytes", max_html_bytes, 1024, HARD_MAX_HTML_BYTES),
        ("max_total_bytes", max_total_bytes, 1024, HARD_MAX_TOTAL_BYTES),
        ("max_requests_per_page", max_requests_per_page, 1, HARD_MAX_REQUESTS_PER_PAGE),
        ("max_screenshot_bytes", max_screenshot_bytes, 1024, HARD_MAX_SCREENSHOT_BYTES),
    ]
    limits: dict[str, int] = {}
    for name, value, minimum, maximum in checks:
        if not _is_bounded_nonneg_int(value, minimum, maximum):
            raise ValueError(f"Invalid limit: {name}")
        limits[name] = value
    return limits


def validate_origin(origin: str) -> tuple[str, tuple[str, str, int]]:
    """Validate an explicit loopback HTTP dev origin without path, query, fragment, or auth."""
    if not isinstance(origin, str) or not origin or not origin.isprintable():
        raise ValueError("Origin must be a printable loopback HTTP origin")
    if any(ch.isspace() for ch in origin) or "\\" in origin:
        raise ValueError("Origin must not contain whitespace or backslashes")
    parts = urlsplit(origin)
    if parts.scheme != "http":
        raise ValueError("Origin must use http")
    if parts.username is not None or parts.password is not None:
        raise ValueError("Origin must not include credentials")
    if parts.path or parts.query or parts.fragment:
        raise ValueError("Origin must not include path, query, or fragment")
    host = parts.hostname
    if host not in LOOPBACK_HOSTS:
        raise ValueError("Origin host must be 127.0.0.1, localhost, or [::1]")
    raw_port = parts.port
    if raw_port is not None and not 1 <= raw_port <= 65535:
        raise ValueError("Origin port out of range")
    host_fmt = f"[{host}]" if ":" in host else host
    expected_netloc = f"{host_fmt}:{raw_port}" if raw_port is not None else host_fmt
    if parts.netloc.lower() != expected_netloc:
        raise ValueError("Origin netloc must be canonical")
    port = raw_port if raw_port is not None else 80
    return f"http://{expected_netloc}", ("http", host, port)


def validate_path(path: str) -> str:
    """Validate an explicit same-origin path without query, fragment, traversal, or control chars."""
    if (
        not isinstance(path, str)
        or not path
        or not path.startswith("/")
        or path.startswith("//")
        or not path.isprintable()
        or "\\" in path
        or "?" in path
        or "#" in path
        or any(ch.isspace() for ch in path)
    ):
        raise ValueError("Invalid same-origin path")
    decoded = unquote(path)
    if (
        "\x00" in decoded
        or "\\" in decoded
        or not decoded.isprintable()
        or any(segment in (".", "..") for segment in decoded.split("/"))
    ):
        raise ValueError("Invalid path segment")
    return path


def _same_origin_url(
    origin_key: tuple[str, str, int], url: str
) -> tuple[bool, str | None]:
    if (
        not isinstance(url, str)
        or not url
        or not url.isprintable()
        or "\\" in url
        or any(ch.isspace() for ch in url)
    ):
        return False, "blocked_external"
    try:
        parts = urlsplit(url)
        raw_port = parts.port
    except ValueError:
        return False, "blocked_external"
    if parts.username is not None or parts.password is not None:
        return False, "blocked_credentials"
    host = parts.hostname
    if parts.scheme != origin_key[0] or host != origin_key[1]:
        return False, "blocked_external"
    if raw_port is not None and not 1 <= raw_port <= 65535:
        return False, "blocked_external"
    port = raw_port if raw_port is not None else 80
    if port != origin_key[2]:
        return False, "blocked_external"
    host_fmt = f"[{host}]" if ":" in host else host
    expected_netloc = f"{host_fmt}:{raw_port}" if raw_port is not None else host_fmt
    if parts.netloc.lower() != expected_netloc:
        return False, "blocked_external"
    decoded = unquote(parts.path)
    if (
        "\x00" in decoded
        or "\\" in decoded
        or not decoded.isprintable()
        or any(segment in (".", "..") for segment in decoded.split("/"))
    ):
        return False, "blocked_external"
    return True, None


def _clean_header_text(value: str) -> str:
    collapsed = re.sub(r"[\r\n\t]+", " ", value)
    printable = "".join(ch for ch in collapsed if ch.isprintable())
    return printable.strip()[:MAX_HEADER_VALUE_LEN]


def _sanitize_location(
    raw: str, base_url: str, origin_key: tuple[str, str, int]
) -> tuple[str | None, dict[str, bool]]:
    flags: dict[str, bool] = {}
    if not isinstance(raw, str):
        return None, {"invalid_location": True}
    cleaned = raw.strip()
    if (
        not cleaned
        or not cleaned.isprintable()
        or "\\" in cleaned
        or any(ch.isspace() for ch in cleaned)
    ):
        return None, {"invalid_location": True}
    try:
        resolved = urljoin(base_url, cleaned)
        parts = urlsplit(resolved)
        raw_port = parts.port
    except ValueError:
        return None, {"invalid_location": True}
    if parts.username is not None or parts.password is not None:
        return None, {"external_location": True, "blocked_credentials": True}
    if parts.scheme != origin_key[0] or parts.hostname != origin_key[1]:
        return None, {"external_location": True}
    if raw_port is not None and not 1 <= raw_port <= 65535:
        return None, {"invalid_location": True}
    port = raw_port if raw_port is not None else 80
    if port != origin_key[2]:
        return None, {"external_location": True}
    host_fmt = f"[{origin_key[1]}]" if ":" in origin_key[1] else origin_key[1]
    expected_netloc = f"{host_fmt}:{raw_port}" if raw_port is not None else host_fmt
    if parts.netloc.lower() != expected_netloc:
        return None, {"invalid_location": True}
    if parts.query:
        flags["had_query"] = True
    if parts.fragment:
        flags["had_fragment"] = True
    try:
        path = validate_path(parts.path or "/")
    except ValueError:
        return None, {"invalid_location": True}
    return path, flags


def _redact_link_header(
    value: str, base_url: str, origin_key: tuple[str, str, int]
) -> str:
    def replace(match: re.Match[str]) -> str:
        target = match.group(1).strip()
        sanitized, flags = _sanitize_location(target, base_url, origin_key)
        if sanitized is None:
            if flags.get("external_location"):
                return "<[redacted-external]>"
            return "<[redacted-invalid]>"
        suffix = "?[redacted]" if flags.get("had_query") else ""
        return f"<{sanitized}{suffix}>"

    return _clean_header_text(re.sub(r"<([^>]*)>", replace, value))


def _sanitize_header_pairs(
    pairs: list[tuple[str, str]],
    base_url: str,
    origin_key: tuple[str, str, int],
) -> tuple[dict[str, str], str | None, dict[str, object]]:
    grouped: dict[str, list[str]] = {}
    redacted_count = 0
    for raw_name, raw_value in pairs:
        if not isinstance(raw_name, str) or not isinstance(raw_value, str):
            redacted_count += 1
            continue
        name = raw_name.strip().lower()
        if name not in ALLOWED_RESPONSE_HEADERS:
            redacted_count += 1
            continue
        grouped.setdefault(name, []).append(raw_value)

    safe_headers: dict[str, str] = {}
    flags: dict[str, object] = {"redacted_header_count": redacted_count}
    robots_value: str | None = None

    for name in sorted(grouped):
        values = grouped[name]
        if name == "location":
            sanitized, loc_flags = _sanitize_location(values[0], base_url, origin_key)
            flags.update(loc_flags)
            if sanitized is not None:
                safe_headers["location"] = sanitized
            elif loc_flags.get("external_location"):
                safe_headers["location"] = "[redacted-external-location]"
            else:
                safe_headers["location"] = "[redacted-invalid-location]"
        elif name == "link":
            joined = ", ".join(v.strip() for v in values if v.strip())
            if joined:
                safe_headers["link"] = _redact_link_header(joined, base_url, origin_key)
        elif name == "x-robots-tag":
            joined = _clean_header_text(", ".join(v.strip() for v in values if v.strip()))
            if joined:
                safe_headers["x-robots-tag"] = joined
                robots_value = joined
        else:
            joined = _clean_header_text(", ".join(v.strip() for v in values if v.strip()))
            if joined:
                safe_headers[name] = joined

    return safe_headers, robots_value, flags


def _extract_headers(
    response: object | None, base_url: str, origin_key: tuple[str, str, int]
) -> tuple[dict[str, str], str | None, dict[str, object]]:
    if response is None:
        return {}, None, {"redacted_header_count": 0}
    pairs: list[tuple[str, str]] = []
    headers_array_fn = getattr(response, "headers_array", None)
    all_headers_fn = getattr(response, "all_headers", None)
    if callable(headers_array_fn):
        raw_items = headers_array_fn() or []
        for entry in raw_items:
            if isinstance(entry, dict) and "name" in entry and "value" in entry:
                pairs.append((entry["name"], entry["value"]))
    elif callable(all_headers_fn):
        raw_map = all_headers_fn() or {}
        if isinstance(raw_map, dict):
            pairs.extend(raw_map.items())
    else:
        raw_map = getattr(response, "headers", None) or {}
        if isinstance(raw_map, dict):
            pairs.extend(raw_map.items())
    return _sanitize_header_pairs(pairs, base_url, origin_key)


def _is_html_content_type(headers: dict[str, str]) -> bool:
    ctype = headers.get("content-type", "")
    if not ctype:
        return True
    media_type = ctype.split(";", 1)[0].strip().lower()
    return media_type in ("text/html", "application/xhtml+xml")


def _read_first_html(response: object, max_html_bytes: int) -> tuple[str | None, str | None]:
    body_fn = getattr(response, "body", None)
    if callable(body_fn):
        raw = body_fn()
        if not isinstance(raw, (bytes, bytearray)):
            return None, "navigation_error"
        if len(raw) > max_html_bytes:
            return None, "html_too_large"
        if b"\x00" in raw:
            return None, "non_html_content_type"
        return bytes(raw).decode("utf-8-sig", errors="replace"), None
    text_fn = getattr(response, "text", None)
    if callable(text_fn):
        text = text_fn()
        if not isinstance(text, str):
            return None, "navigation_error"
        if len(text.encode("utf-8")) > max_html_bytes:
            return None, "html_too_large"
        if "\x00" in text:
            return None, "non_html_content_type"
        return text.removeprefix("\ufeff"), None
    return None, None


def _read_dom_html(page: object, max_html_bytes: int) -> tuple[str | None, str | None]:
    dom = page.content()
    if not isinstance(dom, str):
        return None, "navigation_error"
    # Serialize only open shadow anchors, headings and paragraphs, never execute or modify the original DOM.
    if callable(getattr(page, "evaluate", None)):
        anchors = page.evaluate("""limit => {
            const queue = [document], links = [];
            let size = 0;
            for (const root of queue) {
                for (const el of root.querySelectorAll("*")) {
                    if (el.shadowRoot) queue.push(el.shadowRoot);
                    if (root === document || !el.matches("a[href],h1,h2,h3,h4,h5,h6,p,img,li")) continue;
                    const a = document.createElement(el.localName);
                    if (el.localName === "a") {
                        a.href = el.href;
                        a.rel = el.rel;
                    }
                    if (el.localName === "img" && el.hasAttribute("alt")) a.alt = el.alt;
                    a.textContent = el.textContent;
                    if (el.localName === "a" && !a.textContent.trim()) {
                        a.textContent = el.getAttribute("aria-label") || el.querySelector("img[alt]")?.alt || "";
                    }
                    const html = a.outerHTML;
                    if ((size += html.length) > limit) return false;
                    links.push(html);
                }
            }
            return links.join("");
        }""", max_html_bytes)
        if anchors is False:
            return None, "html_too_large"
        if isinstance(anchors, str):
            end = dom.lower().rfind("</body>")
            dom = dom[:end] + anchors + dom[end:] if end >= 0 else dom + anchors
    if len(dom.encode("utf-8")) > max_html_bytes:
        return None, "html_too_large"
    if "\x00" in dom:
        return None, "non_html_content_type"
    return dom.removeprefix("\ufeff"), None


def _dedupe_paths(paths: list[str], max_pages: int) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for raw in paths:
        validated = validate_path(raw)
        if validated not in seen:
            seen.add(validated)
            ordered.append(validated)
            if len(ordered) > max_pages:
                raise ValueError("Route count exceeds max_pages")
    if not ordered:
        raise ValueError("Provide at least one same-origin path")
    return ordered


def _read_bounded_text(path: Path, max_bytes: int) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError("Invalid local input file")
    size = path.stat().st_size
    if size > max_bytes:
        raise ValueError("Input file exceeds size limit")
    return path.read_text(encoding="utf-8-sig")


def _read_paths_file(path: Path, max_pages: int) -> list[str]:
    text = _read_bounded_text(path, MAX_PATHS_FILE_BYTES)
    collected: list[str] = []
    for line in text.splitlines():
        item = line.split("#", 1)[0].strip()
        if not item:
            continue
        collected.append(item)
        if len(collected) > max_pages * 4:
            raise ValueError("Paths file exceeds line limit")
    return _dedupe_paths(collected, max_pages)


def _prepare_screenshot_dir(path: Path) -> Path:
    if path.is_symlink():
        raise ValueError("Screenshot directory must not be a symlink")
    if path.exists() and not path.is_dir():
        raise ValueError("Screenshot path must be a directory")
    path.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        raise ValueError("Invalid screenshot directory")
    return path.resolve(strict=True)


def _check_output_path(path: Path, overwrite: bool) -> None:
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("Invalid output path")
    if path.exists() and not overwrite:
        raise ValueError("Output file already exists")


def _write_json_safe(
    path: Path, data: object, max_bytes: int, overwrite: bool = False
) -> int:
    _check_output_path(path, overwrite)
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    if len(payload) > max_bytes:
        raise ValueError("Output JSON exceeds size limit")
    flags = os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    flags |= os.O_TRUNC if overwrite else os.O_EXCL
    fd = os.open(path, flags, 0o600)
    try:
        stream = os.fdopen(fd, "wb")
    except Exception:
        os.close(fd)
        raise
    with stream:
        stream.write(payload)
    return len(payload)


def validate_deployment_payload(data: dict, max_bytes: int = HARD_MAX_TOTAL_BYTES) -> dict:
    """Validate output payload against gsc_deployment.py invariants and byte limits."""
    if not isinstance(data, dict):
        raise ValueError("Deployment payload must be a JSON object")
    for route, item in data.items():
        validate_path(route)
        if not isinstance(item, dict) or item.keys() - ALLOWED_DEPLOYMENT_KEYS:
            raise ValueError("Deployment entry contains invalid keys")
        if any(not isinstance(v, str) for k, v in item.items() if k != "status"):
            raise ValueError("Deployment string fields must be strings")
        if "location" in item:
            validate_path(item["location"])
        if "status" in item and not _is_valid_status(item["status"]):
            raise ValueError("Deployment status must be an HTTP status integer")
    encoded = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
    if len(encoded) > max_bytes:
        raise ValueError("Deployment JSON exceeds byte limit")
    return data


def _deployment_size_bytes(data: dict) -> int:
    return len(json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8"))


def _merge_deployment_entry(
    deployment: dict[str, dict[str, object]],
    path: str,
    entry: dict[str, object],
    *,
    is_direct: bool,
) -> None:
    existing = deployment.get(path)
    if existing is None:
        deployment[path] = dict(entry)
        return
    if is_direct:
        if "html" in entry or "html" not in existing or existing.get("status") != entry.get("status"):
            deployment[path] = dict(entry)
    elif "html" not in existing and "html" in entry:
        deployment[path] = dict(entry)


def compare_first_html_vs_dom(
    page_url: str,
    first_html: str | None,
    dom: str | None,
) -> dict[str, object]:
    """Compare initial server HTML and rendered DOM SEO signals without storing raw markup."""
    result: dict[str, object] = {
        "first_html_available": first_html is not None,
        "dom_available": dom is not None,
        "first_html_bytes": len(first_html.encode("utf-8")) if first_html is not None else None,
        "dom_bytes": len(dom.encode("utf-8")) if dom is not None else None,
        "first_html_sha256": _sha256_hex(first_html) if first_html is not None else None,
        "dom_sha256": _sha256_hex(dom) if dom is not None else None,
        "markup_changed": None,
        "seo_changed": None,
        "changed_fields": [],
        "first_html_findings": [],
        "dom_findings": [],
        "added_findings": [],
        "removed_findings": [],
        "schema_types_added": [],
        "schema_types_removed": [],
    }
    first_report = (
        inspect_markup(page_url, first_html, include_metadata=True, full_metadata=True)[0]
        if first_html is not None
        else None
    )
    dom_report = (
        inspect_markup(page_url, dom, include_metadata=True, full_metadata=True)[0]
        if dom is not None
        else None
    )
    if first_report is not None:
        result["first_html_findings"] = sorted({f["code"] for f in first_report["findings"]})
    if dom_report is not None:
        result["dom_findings"] = sorted({f["code"] for f in dom_report["findings"]})
    if first_report is None or dom_report is None:
        return result

    assert first_html is not None and dom is not None
    result["markup_changed"] = result["first_html_sha256"] != result["dom_sha256"]
    first_meta = first_report["metadata"]
    dom_meta = dom_report["metadata"]
    changed_fields: list[str] = []
    for meta_key, label in (
        ("titles", "title"),
        ("descriptions", "description"),
        ("headings", "h1"),
        ("resolved_canonical", "resolved_canonical"),
        ("robots", "robots"),
        ("schema_types", "schema_types"),
        ("language", "lang"),
        ("alternates", "hreflang"),
        ("links", "link_targets"),
        ("nofollow", "nofollow"),
        ("_copy", "copy_or_anchors"),
    ):
        if first_meta[meta_key] != dom_meta[meta_key]:
            changed_fields.append(label)

    first_codes = set(result["first_html_findings"])
    dom_codes = set(result["dom_findings"])
    first_schemas = set(first_meta["schema_types"])
    dom_schemas = set(dom_meta["schema_types"])
    result["changed_fields"] = changed_fields
    result["added_findings"] = sorted(dom_codes - first_codes)
    result["removed_findings"] = sorted(first_codes - dom_codes)
    result["schema_types_added"] = sorted(dom_schemas - first_schemas)
    result["schema_types_removed"] = sorted(first_schemas - dom_schemas)
    result["seo_changed"] = bool(
        changed_fields or result["added_findings"] or result["removed_findings"]
    )
    return result


def _collect_redirect_chain(
    response: object,
    origin_key: tuple[str, str, int],
    max_redirects: int,
) -> tuple[list[dict[str, object]], dict[str, dict[str, object]], str | None]:
    final_request = getattr(response, "request", None)
    if final_request is None:
        return [], {}, "no_response"

    reversed_requests: list[object] = []
    seen_req_ids: set[int] = set()
    cursor: object | None = final_request
    while cursor is not None and len(reversed_requests) <= max_redirects + 5:
        cid = id(cursor)
        if cid in seen_req_ids:
            return [], {}, "redirect_loop"
        seen_req_ids.add(cid)
        reversed_requests.append(cursor)
        cursor = getattr(cursor, "redirected_from", None)
    if cursor is not None:
        return [], {}, "redirect_limit"

    chain_requests = list(reversed(reversed_requests))
    hops: list[dict[str, object]] = []
    hop_deployment: dict[str, dict[str, object]] = {}
    seen_redirect_sources: set[str] = set()
    error_code: str | None = None

    for idx, hop_req in enumerate(chain_requests):
        hop_url = getattr(hop_req, "url", "")
        allowed, block_reason = _same_origin_url(origin_key, hop_url)
        if not allowed:
            return hops, hop_deployment, (
                "blocked_credentials"
                if block_reason == "blocked_credentials"
                else "external_redirect_blocked"
            )
        hop_parts = urlsplit(hop_url)
        try:
            hop_path = validate_path(hop_parts.path or "/")
        except ValueError:
            return hops, hop_deployment, "invalid_redirect_location"

        if idx == len(chain_requests) - 1:
            hop_resp: object | None = response
        else:
            resp_fn = getattr(hop_req, "response", None)
            hop_resp = resp_fn() if callable(resp_fn) else None

        raw_status = getattr(hop_resp, "status", None) if hop_resp is not None else None
        hop_status = raw_status if _is_valid_status(raw_status) else None
        hop_headers, hop_robots, hop_flags = _extract_headers(hop_resp, hop_url, origin_key)

        hop_entry: dict[str, object] = {
            "path": hop_path,
            "status": hop_status,
            "headers": hop_headers,
            "had_query": bool(hop_parts.query),
            "redacted_header_count": int(hop_flags.get("redacted_header_count", 0)),
        }
        if hop_parts.fragment:
            hop_entry["had_fragment"] = True
        if hop_flags.get("had_query"):
            hop_entry["location_had_query"] = True
        if hop_flags.get("had_fragment"):
            hop_entry["location_had_fragment"] = True

        dep_entry: dict[str, object] = {}
        if hop_status is not None:
            dep_entry["status"] = hop_status
        if hop_robots:
            dep_entry["robots"] = hop_robots

        is_redirect = hop_status in REDIRECT_STATUSES or idx < len(chain_requests) - 1
        if is_redirect:
            loc = hop_headers.get("location")
            if hop_flags.get("external_location"):
                hop_entry["external_location"] = True
                if error_code is None:
                    error_code = (
                        "blocked_credentials"
                        if hop_flags.get("blocked_credentials")
                        else "external_redirect_blocked"
                    )
            elif hop_flags.get("invalid_location"):
                hop_entry["invalid_location"] = True
                if error_code is None:
                    error_code = "invalid_redirect_location"
            elif loc and loc.startswith("/"):
                hop_entry["location"] = loc
                dep_entry["location"] = loc
            elif idx < len(chain_requests) - 1:
                next_parts = urlsplit(getattr(chain_requests[idx + 1], "url", ""))
                try:
                    next_path = validate_path(next_parts.path or "/")
                except ValueError:
                    next_path = None
                if next_path is not None:
                    hop_entry["location"] = next_path
                    dep_entry["location"] = next_path

            if hop_path in seen_redirect_sources and error_code is None:
                error_code = "redirect_loop"
            seen_redirect_sources.add(hop_path)
            if dep_entry:
                _merge_deployment_entry(hop_deployment, hop_path, dep_entry, is_direct=False)

        hops.append(hop_entry)

    if len(chain_requests) - 1 > max_redirects and error_code is None:
        error_code = "redirect_limit"

    final_path = hops[-1]["path"]
    if (
        len(chain_requests) > 1
        and isinstance(final_path, str)
        and final_path in seen_redirect_sources
        and error_code is None
        and hops[-1]["status"] in REDIRECT_STATUSES
    ):
        error_code = "redirect_loop"

    return hops, hop_deployment, error_code


def _empty_console_counts() -> dict[str, int]:
    return {
        "error_count": 0,
        "warning_count": 0,
        "page_error_count": 0,
        "total_failure_count": 0,
    }


def _empty_network_counts() -> dict[str, int]:
    return {
        "failed_count": 0,
        "http_error_count": 0,
        "blocked_external_count": 0,
        "blocked_credentials_count": 0,
        "blocked_redirect_limit_count": 0,
        "request_limit_count": 0,
    }


def _build_summary(pages: list[dict[str, object]]) -> dict[str, object]:
    captured = sum(1 for page in pages if page["state"] == "captured")
    failed = len(pages) - captured
    http_errors = sum(
        1 for page in pages if isinstance(page.get("status"), int) and page["status"] >= 400
    )
    console_error_total = 0
    console_warning_total = 0
    page_error_total = 0
    network_failed_total = 0
    blocked_external_total = 0
    blocked_credentials_total = 0
    blocked_redirect_limit_total = 0
    request_limit_total = 0
    for page in pages:
        console = page.get("console")
        if isinstance(console, dict):
            console_error_total += console["error_count"]
            console_warning_total += console["warning_count"]
            page_error_total += console["page_error_count"]
        network = page.get("network")
        if isinstance(network, dict):
            network_failed_total += network["failed_count"]
            blocked_external_total += network["blocked_external_count"]
            blocked_credentials_total += network["blocked_credentials_count"]
            blocked_redirect_limit_total += network["blocked_redirect_limit_count"]
            request_limit_total += network["request_limit_count"]
    if failed == 0:
        status = "ok"
    elif captured == 0:
        status = "failed"
    else:
        status = "partial_failure"
    return {
        "requested_routes": len(pages),
        "captured_routes": captured,
        "failed_routes": failed,
        "http_error_routes": http_errors,
        "console_error_total": console_error_total,
        "console_warning_total": console_warning_total,
        "page_error_total": page_error_total,
        "network_failed_total": network_failed_total,
        "blocked_external_total": blocked_external_total,
        "blocked_credentials_total": blocked_credentials_total,
        "blocked_redirect_limit_total": blocked_redirect_limit_total,
        "request_limit_total": request_limit_total,
        "status": status,
    }


def _load_playwright():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("playwright_unavailable") from exc
    return sync_playwright


def _take_screenshot(
    page: object,
    screenshot_dir: Path,
    index: int,
    device: str,
    route_path: str,
    timeout_ms: int,
    max_screenshot_bytes: int,
) -> tuple[dict[str, object], str | None]:
    digest = _sha256_hex(route_path)[:12]
    filename = f"{index:03d}-{device}-{digest}.png"
    target = screenshot_dir / filename
    try:
        if target.is_symlink() or target.resolve(strict=False).parent != screenshot_dir:
            return {"captured": False, "error_code": "screenshot_failed"}, "screenshot_failed"
        page.screenshot(
            path=str(target),
            full_page=False,
            timeout=timeout_ms,
            animations="disabled",
        )
        if target.is_symlink() or not target.is_file():
            return {"captured": False, "error_code": "screenshot_failed"}, "screenshot_failed"
        raw = target.read_bytes()
        if len(raw) > max_screenshot_bytes:
            target.unlink(missing_ok=True)
            return (
                {"captured": False, "error_code": "screenshot_too_large"},
                "screenshot_too_large",
            )
        return (
            {
                "captured": True,
                "file": filename,
                "bytes": len(raw),
                "sha256": _sha256_hex(raw),
            },
            None,
        )
    except Exception:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        return {"captured": False, "error_code": "screenshot_failed"}, "screenshot_failed"


def _make_failed_page_record(
    route_path: str,
    captured_at: str,
    error_code: str,
    *,
    console: dict[str, int] | None = None,
    network: dict[str, int] | None = None,
) -> dict[str, object]:
    return {
        "path": route_path,
        "final_path": None,
        "state": "failed",
        "error_code": error_code,
        "http_error": False,
        "captured_at": captured_at,
        "status": None,
        "headers": {},
        "redacted_header_count": 0,
        "redirect_chain": [],
        "first_html_vs_dom": compare_first_html_vs_dom("", None, None),
        "console": console if console is not None else _empty_console_counts(),
        "network": network if network is not None else _empty_network_counts(),
    }


def _settle(page, minimum, deadline, expected, critical=False, critical_ms=8000, activity=None):
    """Watch late changes without extending the caller's deadline."""
    observer = page.evaluate_handle("""() => {
        const state = {n: 0}
        const obs = new MutationObserver(records => { state.n += records.length })
        obs.observe(document, {subtree:true, childList:true, characterData:true, attributes:true,
            attributeFilter:['name','content','href','rel','lang','hreflang','alt','src','data-serpweft-ready']})
        return {read: () => [state.n, document.documentElement.getAttribute("data-serpweft-ready")], stop: () => obs.disconnect()}
    }""")
    elapsed = previous = quiet = 0
    try:
        window = critical_ms if critical else 5000
        serial = activity["serial"] if activity else 0
        while elapsed < window:
            step = min(250, window-elapsed)
            if time.monotonic() + step/1000 > deadline:
                raise TimeoutError
            page.wait_for_timeout(step)
            if page.url != expected:
                raise ValueError("Route changed during observation")
            count, ready = observer.evaluate("o => o.read()")
            idle = not activity or (not activity["pending"] and serial == activity["serial"])
            if activity:
                serial = activity["serial"]
            quiet = quiet+step if count == previous and idle else 0
            previous = count
            elapsed += step
            if not critical and elapsed >= minimum and quiet >= 750 and ready == 'true':
                break
        return elapsed, previous, quiet >= 750 and ready in (None, 'true')
    finally:
        try:
            observer.evaluate("o => o.stop()")
            observer.dispose()
        except Exception:
            pass  # Navigation can destroy the execution context.


def capture_pages(
    origin: str,
    paths: list[str],
    *,
    device: str = "desktop",
    wait_until: str = "load",
    settle_ms: int = 0,
    adaptive: bool = False,
    critical: bool = False,
    critical_ms: int = 12500,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
    total_timeout_s: int = DEFAULT_TOTAL_TIMEOUT_S,
    max_pages: int = DEFAULT_MAX_PAGES,
    max_redirects: int = DEFAULT_MAX_REDIRECTS,
    max_html_bytes: int = DEFAULT_MAX_HTML_BYTES,
    max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES,
    max_requests_per_page: int = DEFAULT_MAX_REQUESTS_PER_PAGE,
    screenshot_dir: Path | None = None,
    max_screenshot_bytes: int = DEFAULT_MAX_SCREENSHOT_BYTES,
    playwright_factory=None,
    scripting: bool = True,
) -> tuple[dict[str, object], dict[str, object]]:
    """Capture same-origin loopback routes using optional Playwright in a fresh isolated context."""
    canonical_origin, origin_key = validate_origin(origin)
    if device not in DEVICES:
        raise ValueError("Invalid device profile")
    if type(critical_ms) is not int or not 8000 <= critical_ms <= 20000:
        raise ValueError("Invalid critical window")
    if type(settle_ms) is not int or not 0 <= settle_ms <= min(5000,timeout_ms):
        raise ValueError("Invalid settle delay")
    if wait_until not in ("load", "domcontentloaded", "networkidle"):
        raise ValueError("Invalid wait_until mode")
    limits = _validate_limits(
        timeout_ms=timeout_ms,
        total_timeout_s=total_timeout_s,
        max_pages=max_pages,
        max_redirects=max_redirects,
        max_html_bytes=max_html_bytes,
        max_total_bytes=max_total_bytes,
        max_requests_per_page=max_requests_per_page,
        max_screenshot_bytes=max_screenshot_bytes,
    )
    unique_paths = _dedupe_paths(paths, limits["max_pages"])
    resolved_shot_dir = _prepare_screenshot_dir(screenshot_dir) if screenshot_dir is not None else None

    factory = playwright_factory if playwright_factory is not None else _load_playwright()
    profile = DEVICES[device]
    started_at = _utc_now()
    deadline = time.monotonic() + limits["total_timeout_s"]

    deployment: dict[str, dict[str, object]] = {}
    page_records: list[dict[str, object]] = []

    active: dict[str, object] = {
        "console": _empty_console_counts(),
        "network": _empty_network_counts(),
        "aborted_ids": set(),
        "req_refs": [],
        "request_count": 0,
        "doc_nav_count": 0,
        "doc_block_reason": None,
        "main_frame": None,
    }

    def reset_active() -> None:
        active["console"] = _empty_console_counts()
        active["network"] = _empty_network_counts()
        active["aborted_ids"] = set()
        active["req_refs"] = []
        active["request_count"] = 0
        active["doc_nav_count"] = 0
        active["doc_block_reason"] = None
        active["main_frame"] = None

    def route_handler(route) -> None:
        req = route.request
        req_url = getattr(req, "url", "")
        network: dict[str, int] = active["network"]  # type: ignore[assignment]
        aborted_ids: set[int] = active["aborted_ids"]  # type: ignore[assignment]
        req_refs: list[object] = active["req_refs"]  # type: ignore[assignment]

        is_nav_fn = getattr(req, "is_navigation_request", None)
        is_nav = bool(is_nav_fn()) if callable(is_nav_fn) else False
        req_frame = getattr(req, "frame", None)
        main_frame = active["main_frame"]
        is_main_doc = is_nav and (req_frame is None or main_frame is None or req_frame == main_frame)

        def abort(counter_key: str, doc_reason: str | None = None) -> None:
            network[counter_key] += 1
            aborted_ids.add(id(req))
            req_refs.append(req)
            if is_main_doc and doc_reason is not None and active["doc_block_reason"] is None:
                active["doc_block_reason"] = doc_reason
            route.abort("blockedbyclient")

        allowed, reason = _same_origin_url(origin_key, req_url)
        if not allowed:
            if reason == "blocked_credentials":
                abort("blocked_credentials_count", "blocked_credentials")
            else:
                abort("blocked_external_count", "external_redirect_blocked")
            return

        req_headers = getattr(req, "headers", None) or {}
        if isinstance(req_headers, dict) and any(
            isinstance(key, str) and key.lower() in CREDENTIAL_HEADERS for key in req_headers
        ):
            abort("blocked_credentials_count", "blocked_credentials")
            return

        active["request_count"] = int(active["request_count"]) + 1  # type: ignore[arg-type]
        if int(active["request_count"]) > limits["max_requests_per_page"]:  # type: ignore[arg-type]
            abort("request_limit_count", "capture_limit_exceeded")
            return

        if is_main_doc:
            active["doc_nav_count"] = int(active["doc_nav_count"]) + 1  # type: ignore[arg-type]
            if int(active["doc_nav_count"]) > limits["max_redirects"] + 1:  # type: ignore[arg-type]
                abort("blocked_redirect_limit_count", "redirect_limit")
                return

        route.continue_()

    with factory() as playwright:
        browser = None
        context = None
        try:
            channel = os.environ.get("SERPWEFT_BROWSER_CHANNEL") or None
            if channel not in (None, "chrome", "msedge"):
                raise ValueError("Choose chrome or msedge")
            browser = playwright.chromium.launch(
                headless=True, channel=channel,
                args=[*(["--disable-gpu"] if sys.platform=="win32" and resolved_shot_dir else []),
                      "--proxy-server=http://127.0.0.1:0",
                      "--proxy-bypass-list=<-loopback>;" + canonical_origin,
                      "--disable-background-networking"],
            )
            context = browser.new_context(
                **({"user_agent": "Mozilla/5.0 (Linux; Android 13; Mobile) AppleWebKit/537.36 "
                                  "Chrome/" + str(getattr(browser,"version","120.0")) + " Mobile Safari/537.36"}
                   if profile["is_mobile"] else {}),
                viewport=dict(profile["viewport"]),  # type: ignore[arg-type]
                is_mobile=bool(profile["is_mobile"]),
                has_touch=bool(profile["has_touch"]),
                device_scale_factor=int(profile["device_scale_factor"]),  # type: ignore[arg-type]
                service_workers="block",
                ignore_https_errors=False,
                accept_downloads=False,
                bypass_csp=False,
                java_script_enabled=scripting,
            )
            context.route("**/*", route_handler)
            if hasattr(context, "route_web_socket"):
                context.route_web_socket("**/*", lambda socket: socket.close())

            for index, route_path in enumerate(unique_paths, 1):
                captured_at = _utc_now()
                if time.monotonic() >= deadline:
                    page_records.append(
                        _make_failed_page_record(route_path, captured_at, "capture_limit_exceeded")
                    )
                    continue

                reset_active()
                page = None
                try:
                    context.clear_cookies()
                    page = context.new_page()
                    active["main_frame"] = getattr(page, "main_frame", None)
                    console: dict[str, int] = active["console"]  # type: ignore[assignment]
                    network: dict[str, int] = active["network"]  # type: ignore[assignment]
                    aborted_ids: set[int] = active["aborted_ids"]  # type: ignore[assignment]

                    timing = {"delay_ms":settle_ms, "hydration_hints":0}

                    def on_console(msg) -> None:
                        kind = getattr(msg, "type", "")
                        if settle_ms and kind in ("error","warning") and "hydrat" in getattr(msg,"text","").lower():
                            timing["hydration_hints"] += 1
                        if kind == "error":
                            console["error_count"] += 1
                            console["total_failure_count"] += 1
                        elif kind == "warning":
                            console["warning_count"] += 1

                    def on_page_error(_err) -> None:
                        console["page_error_count"] += 1
                        console["total_failure_count"] += 1

                    def on_request_failed(req) -> None:
                        if id(req) not in aborted_ids:
                            network["failed_count"] += 1

                    def on_response(resp) -> None:
                        resp_url = getattr(resp, "url", "")
                        if not _same_origin_url(origin_key, resp_url)[0]:
                            return
                        status_val = getattr(resp, "status", None)
                        if _is_valid_status(status_val) and status_val >= 400:
                            network["http_error_count"] += 1

                    activity = {"serial":0, "pending":set()}
                    if adaptive:
                        def started(req, state=activity):
                            state["serial"] += 1
                            state["pending"].add(id(req))
                        def finished(req, state=activity):
                            state["serial"] += 1
                            state["pending"].discard(id(req))
                        page.on("request",started)
                        page.on("requestfinished",finished)
                        page.on("requestfailed",finished)
                    page.on("console", on_console)
                    page.on("pageerror", on_page_error)
                    page.on("requestfailed", on_request_failed)
                    page.on("response", on_response)

                    target_url = canonical_origin + route_path
                    remaining_ms = max(
                        HARD_MIN_TIMEOUT_MS,
                        min(limits["timeout_ms"], int((deadline - time.monotonic()) * 1000)),
                    )
                    try:
                        response = page.goto(
                            target_url,
                            wait_until=wait_until,
                            timeout=remaining_ms,
                        )
                    except Exception as exc:
                        if type(exc).__name__ == "TimeoutError":
                            err = "navigation_timeout"
                        elif isinstance(active["doc_block_reason"], str):
                            err = active["doc_block_reason"]
                        else:
                            err = "navigation_error"
                        page_records.append(
                            _make_failed_page_record(
                                route_path,
                                captured_at,
                                err,
                                console=console,
                                network=network,
                            )
                        )
                        continue

                    if response is None:
                        err = (
                            active["doc_block_reason"]
                            if isinstance(active["doc_block_reason"], str)
                            else "no_response"
                        )
                        page_records.append(
                            _make_failed_page_record(
                                route_path,
                                captured_at,
                                err,
                                console=console,
                                network=network,
                            )
                        )
                        continue

                    resp_url = getattr(response, "url", "")
                    resp_allowed, resp_reason = _same_origin_url(origin_key, resp_url)
                    if not resp_allowed:
                        err = (
                            "blocked_credentials"
                            if resp_reason == "blocked_credentials"
                            else "external_redirect_blocked"
                        )
                        page_records.append(
                            _make_failed_page_record(
                                route_path,
                                captured_at,
                                err,
                                console=console,
                                network=network,
                            )
                        )
                        continue

                    hops, hop_deployment, chain_error = _collect_redirect_chain(
                        response, origin_key, limits["max_redirects"]
                    )
                    for hop_path, hop_entry in hop_deployment.items():
                        candidate = dict(deployment)
                        _merge_deployment_entry(
                            candidate, hop_path, hop_entry, is_direct=(hop_path == route_path)
                        )
                        if _deployment_size_bytes(candidate) <= limits["max_total_bytes"]:
                            deployment = candidate

                    final_status = getattr(response, "status", None)
                    status_int = final_status if _is_valid_status(final_status) else None
                    final_headers, final_robots, final_flags = _extract_headers(
                        response, resp_url, origin_key
                    )
                    final_path = (
                        hops[-1]["path"]
                        if hops and isinstance(hops[-1].get("path"), str)
                        else validate_path(urlsplit(resp_url).path or "/")
                    )
                    final_url = canonical_origin + final_path
                    is_http_error = status_int is not None and status_int >= 400
                    is_html = _is_html_content_type(final_headers)

                    first_html: str | None = None
                    dom_html: str | None = None
                    error_code: str | None = chain_error

                    if error_code is None and status_int not in REDIRECT_STATUSES and status_int != 204:
                        if not is_html:
                            if not is_http_error:
                                error_code = "non_html_content_type"
                        else:
                            first_html, first_err = _read_first_html(
                                response, limits["max_html_bytes"]
                            )
                            if first_err is not None:
                                error_code = first_err
                            else:
                                dom_html, dom_err = _read_dom_html(
                                    page, limits["max_html_bytes"]
                                )
                                if settle_ms and dom_err is None:
                                    if time.monotonic()+settle_ms/1000 > deadline:
                                        raise TimeoutError
                                    if adaptive:
                                        timing["delay_ms"], timing["mutations"], timing["quiet"] = _settle(
                                            page, settle_ms, deadline, resp_url, critical, critical_ms, activity)
                                        timing["pending"] = len(activity["pending"])
                                    else:
                                        page.wait_for_timeout(settle_ms)
                                    if page.url != resp_url:
                                        raise ValueError("Route changed during observation")
                                    late, dom_err = _read_dom_html(page,limits["max_html_bytes"])
                                    timing["early_vs_late"] = compare_first_html_vs_dom(final_url,dom_html,late)
                                    dom_html = late
                                    counts = page.evaluate("""() => {
                                        let roots=0, links=0;
                                        for (const e of document.querySelectorAll('*')) {
                                            if (e.shadowRoot) {
                                                roots++;
                                                links+=e.shadowRoot.querySelectorAll('a[href]').length;
                                            }
                                        }
                                        return [roots,links]
                                    }""")
                                    if isinstance(counts,list) and len(counts)==2 and all(type(n) is int and 0<=n<=10000000 for n in counts):
                                        timing["open_shadow_roots"], timing["shadow_links"] = counts
                                if dom_err is not None:
                                    error_code = dom_err

                    screenshot_info: dict[str, object] | None = None
                    if resolved_shot_dir is not None and error_code is None:
                        screenshot_info, shot_err = _take_screenshot(
                            page,
                            resolved_shot_dir,
                            index,
                            device,
                            route_path,
                            limits["timeout_ms"],
                            limits["max_screenshot_bytes"],
                        )
                        if shot_err is not None and error_code is None:
                            error_code = shot_err

                    dep_final: dict[str, object] = {}
                    if status_int is not None:
                        dep_final["status"] = status_int
                    if final_robots:
                        dep_final["robots"] = final_robots
                    if (
                        status_int in REDIRECT_STATUSES
                        and not final_flags.get("external_location")
                        and not final_flags.get("invalid_location")
                        and final_headers.get("location", "").startswith("/")
                    ):
                        dep_final["location"] = final_headers["location"]
                    if dom_html is not None and error_code is None:
                        dep_final["html"] = dom_html

                    if dep_final:
                        candidate = dict(deployment)
                        _merge_deployment_entry(
                            candidate,
                            final_path,
                            dep_final,
                            is_direct=(final_path == route_path),
                        )
                        if _deployment_size_bytes(candidate) <= limits["max_total_bytes"]:
                            deployment = candidate
                        else:
                            dep_final.pop("html", None)
                            error_code = "capture_limit_exceeded"
                            candidate = dict(deployment)
                            _merge_deployment_entry(
                                candidate,
                                final_path,
                                dep_final,
                                is_direct=(final_path == route_path),
                            )
                            if _deployment_size_bytes(candidate) <= limits["max_total_bytes"]:
                                deployment = candidate

                    comparison = compare_first_html_vs_dom(final_url, first_html, dom_html)
                    record: dict[str, object] = {
                        "path": route_path,
                        "final_path": final_path,
                        "state": "failed" if error_code is not None else "captured",
                        "error_code": error_code,
                        "http_error": is_http_error,
                        "captured_at": captured_at,
                        "status": status_int,
                        "headers": final_headers,
                        "redacted_header_count": int(final_flags.get("redacted_header_count", 0)),
                        "redirect_chain": hops,
                        "first_html_vs_dom": comparison,
                        "console": console,
                        "network": network,
                    }
                    if settle_ms:
                        record["timing"] = timing
                    if screenshot_info is not None:
                        record["screenshot"] = screenshot_info
                    page_records.append(record)
                except Exception as exc:
                    page_records.append(
                        _make_failed_page_record(
                            route_path,
                            captured_at,
                            "route_change_during_settle" if str(exc) == "Route changed during observation" else "context_error",
                            console=active["console"],  # type: ignore[arg-type]
                            network=active["network"],  # type: ignore[arg-type]
                        )
                    )
                finally:
                    if page is not None:
                        try:
                            page.close()
                        except Exception:
                            pass
        finally:
            if context is not None:
                try:
                    context.close()
                except Exception:
                    pass
            if browser is not None:
                try:
                    browser.close()
                except Exception:
                    pass

    finished_at = _utc_now()
    validate_deployment_payload(deployment, limits["max_total_bytes"])
    diagnostics: dict[str, object] = {
        "schema_version": SCHEMA_VERSION,
        "source": "playwright",
        "origin": canonical_origin,
        "device": device,
        "viewport": dict(profile["viewport"]),  # type: ignore[arg-type]
        "started_at": started_at,
        "finished_at": finished_at,
        "captured_at": started_at,
        "limits": limits,
        "summary": _build_summary(page_records),
        "pages": page_records,
        "scope": (
            "Local loopback browser capture diagnostics only. Headers, console messages, "
            "query strings, and error details are redacted."
        ),
    }
    return deployment, diagnostics


def _validate_count_map(
    raw: object, allowed_keys: frozenset[str], *, include_console_total: bool = False
) -> dict[str, int] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.keys() - allowed_keys:
        raise ValueError("Invalid failure counts object")
    out: dict[str, int] = {}
    for key in sorted(allowed_keys):
        val = raw.get(key, 0)
        if not _is_bounded_nonneg_int(val, 0, MAX_COUNTER_VALUE):
            raise ValueError("Invalid failure count")
        out[key] = val
    if include_console_total:
        out["total_failure_count"] = out["error_count"] + out["page_error_count"]
    return out


def _headers_dict_to_pairs(raw_headers: object) -> list[tuple[str, str]]:
    if raw_headers is None:
        return []
    if not isinstance(raw_headers, dict):
        raise ValueError("Headers must be an object")
    pairs: list[tuple[str, str]] = []
    for key, value in raw_headers.items():
        if not isinstance(key, str):
            raise ValueError("Header name must be a string")
        if isinstance(value, str):
            pairs.append((key, value))
        elif isinstance(value, list) and all(isinstance(item, str) for item in value):
            for item in value:
                pairs.append((key, item))
        else:
            raise ValueError("Header value must be a string or list of strings")
    return pairs


def _validate_html_field(raw: object, max_html_bytes: int) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValueError("HTML field must be a string")
    if len(raw.encode("utf-8")) > max_html_bytes:
        raise ValueError("HTML field exceeds max_html_bytes")
    if "\x00" in raw:
        raise ValueError("HTML field contains null byte")
    return raw.removeprefix("\ufeff")


def import_captured_json(
    data_or_path: dict | Path,
    origin: str,
    *,
    device: str = "desktop",
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
    total_timeout_s: int = DEFAULT_TOTAL_TIMEOUT_S,
    max_pages: int = DEFAULT_MAX_PAGES,
    max_redirects: int = DEFAULT_MAX_REDIRECTS,
    max_html_bytes: int = DEFAULT_MAX_HTML_BYTES,
    max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES,
    max_requests_per_page: int = DEFAULT_MAX_REQUESTS_PER_PAGE,
    max_screenshot_bytes: int = DEFAULT_MAX_SCREENSHOT_BYTES,
) -> tuple[dict[str, object], dict[str, object]]:
    """Import already captured JSON (bundle or deployment dict) without Playwright."""
    canonical_origin, origin_key = validate_origin(origin)
    if device not in DEVICES:
        raise ValueError("Invalid device profile")
    limits = _validate_limits(
        timeout_ms=timeout_ms,
        total_timeout_s=total_timeout_s,
        max_pages=max_pages,
        max_redirects=max_redirects,
        max_html_bytes=max_html_bytes,
        max_total_bytes=max_total_bytes,
        max_requests_per_page=max_requests_per_page,
        max_screenshot_bytes=max_screenshot_bytes,
    )
    if isinstance(data_or_path, Path):
        data = json.loads(_read_bounded_text(data_or_path, MAX_IMPORT_BYTES))
    else:
        data = data_or_path
    if not isinstance(data, dict) or not data:
        raise ValueError("Imported JSON must be a non-empty object")

    started_at = _utc_now()
    deployment: dict[str, dict[str, object]] = {}
    page_records: list[dict[str, object]] = []

    if "schema_version" in data or "pages" in data:
        if data.keys() - ALLOWED_IMPORT_BUNDLE_KEYS:
            raise ValueError("Imported bundle contains unknown keys")
        if type(data.get("schema_version")) is not int or data.get("schema_version") != SCHEMA_VERSION:
            raise ValueError("Unsupported capture schema_version")
        if "origin" in data:
            imported_origin, _ = validate_origin(data["origin"])
            if imported_origin != canonical_origin:
                raise ValueError("Imported origin does not match --origin")
        imported_device = data.get("device", device)
        if imported_device not in DEVICES:
            raise ValueError("Invalid device in imported JSON")
        captured_at_bundle = (
            _validate_timestamp(data["captured_at"]) if "captured_at" in data else None
        )
        raw_pages = data.get("pages")
        if not isinstance(raw_pages, list) or not raw_pages or len(raw_pages) > limits["max_pages"]:
            raise ValueError("Imported pages must be a bounded non-empty list")

        for item in raw_pages:
            if not isinstance(item, dict) or item.keys() - ALLOWED_IMPORT_PAGE_KEYS:
                raise ValueError("Imported page contains invalid keys")
            route_path = validate_path(item.get("path", ""))
            state = item.get("state", "captured")
            if state not in ("captured", "failed"):
                raise ValueError("Imported page state must be captured or failed")
            raw_err = item.get("error_code")
            if raw_err is not None and not isinstance(raw_err, str):
                raise ValueError("Imported error_code must be a string")
            error_code: str | None
            if state == "failed":
                error_code = raw_err if raw_err in SAFE_ERROR_CODES else "import_failed_state"
            elif raw_err is not None:
                raise ValueError("Captured page must not specify error_code")
            else:
                error_code = None

            page_ts = (
                _validate_timestamp(item["captured_at"])
                if "captured_at" in item
                else captured_at_bundle
            )
            status = item.get("status")
            if status is not None and not _is_valid_status(status):
                raise ValueError("Imported status must be an HTTP status integer")
            page_url = canonical_origin + route_path
            header_pairs = _headers_dict_to_pairs(item.get("headers"))
            safe_headers, robots_value, header_flags = _sanitize_header_pairs(
                header_pairs, page_url, origin_key
            )
            if "location" in item:
                loc_path, loc_flags = _sanitize_location(item["location"], page_url, origin_key)
                if loc_flags.get("external_location"):
                    error_code = (
                        "blocked_credentials"
                        if loc_flags.get("blocked_credentials")
                        else "external_redirect_blocked"
                    )
                    state = "failed"
                elif loc_flags.get("invalid_location"):
                    raise ValueError("Imported location is invalid")
                elif loc_path is not None:
                    safe_headers["location"] = loc_path
                    if loc_flags.get("had_query"):
                        header_flags["had_query"] = True
                    if loc_flags.get("had_fragment"):
                        header_flags["had_fragment"] = True

            hops: list[dict[str, object]] = []
            raw_chain = item.get("redirect_chain")
            if raw_chain is not None:
                if not isinstance(raw_chain, list) or len(raw_chain) > limits["max_redirects"] + 1:
                    raise ValueError("Imported redirect_chain exceeds limit")
                seen_sources: set[str] = set()
                for idx, raw_hop in enumerate(raw_chain):
                    if not isinstance(raw_hop, dict) or raw_hop.keys() - ALLOWED_IMPORT_HOP_KEYS:
                        raise ValueError("Imported redirect hop contains invalid keys")
                    hop_path = validate_path(raw_hop.get("path", ""))
                    hop_status = raw_hop.get("status")
                    if hop_status is not None and not _is_valid_status(hop_status):
                        raise ValueError("Imported hop status must be an HTTP status integer")
                    hop_url = canonical_origin + hop_path
                    hop_pairs = _headers_dict_to_pairs(raw_hop.get("headers"))
                    hop_headers, hop_robots, hop_flags = _sanitize_header_pairs(
                        hop_pairs, hop_url, origin_key
                    )
                    hop_entry: dict[str, object] = {
                        "path": hop_path,
                        "status": hop_status,
                        "headers": hop_headers,
                        "had_query": bool(raw_hop.get("had_query", False)),
                        "redacted_header_count": int(hop_flags.get("redacted_header_count", 0)),
                    }
                    if raw_hop.get("had_fragment"):
                        hop_entry["had_fragment"] = True
                    hop_dep: dict[str, object] = {}
                    if hop_status is not None:
                        hop_dep["status"] = hop_status
                    if hop_robots:
                        hop_dep["robots"] = hop_robots
                    if "location" in raw_hop:
                        hop_loc, hop_loc_flags = _sanitize_location(
                            raw_hop["location"], hop_url, origin_key
                        )
                        if hop_loc_flags.get("external_location"):
                            hop_entry["external_location"] = True
                            error_code = (
                                "blocked_credentials"
                                if hop_loc_flags.get("blocked_credentials")
                                else "external_redirect_blocked"
                            )
                            state = "failed"
                        elif hop_loc_flags.get("invalid_location"):
                            raise ValueError("Imported hop location is invalid")
                        elif hop_loc is not None:
                            hop_entry["location"] = hop_loc
                            hop_headers["location"] = hop_loc
                            if hop_status in REDIRECT_STATUSES or idx < len(raw_chain) - 1:
                                hop_dep["location"] = hop_loc
                    elif hop_headers.get("location", "").startswith("/"):
                        if hop_status in REDIRECT_STATUSES or idx < len(raw_chain) - 1:
                            hop_entry["location"] = hop_headers["location"]
                            hop_dep["location"] = hop_headers["location"]
                    if hop_status in REDIRECT_STATUSES or idx < len(raw_chain) - 1:
                        if hop_path in seen_sources and error_code is None:
                            error_code = "redirect_loop"
                            state = "failed"
                        seen_sources.add(hop_path)
                        if hop_dep:
                            _merge_deployment_entry(
                                deployment, hop_path, hop_dep, is_direct=(hop_path == route_path)
                            )
                    hops.append(hop_entry)
            else:
                single_hop: dict[str, object] = {
                    "path": route_path,
                    "status": status,
                    "headers": safe_headers,
                    "had_query": bool(header_flags.get("had_query", False)),
                    "redacted_header_count": int(header_flags.get("redacted_header_count", 0)),
                }
                if "location" in safe_headers and safe_headers["location"].startswith("/"):
                    single_hop["location"] = safe_headers["location"]
                hops.append(single_hop)

            first_html = _validate_html_field(item.get("first_html"), limits["max_html_bytes"])
            dom_html = _validate_html_field(item.get("dom"), limits["max_html_bytes"])
            final_path = (
                hops[-1]["path"]
                if hops and isinstance(hops[-1].get("path"), str)
                else route_path
            )
            final_status = (
                hops[-1]["status"]
                if hops and _is_valid_status(hops[-1].get("status"))
                else status
            )
            dep_entry: dict[str, object] = {}
            if final_status is not None:
                dep_entry["status"] = final_status
            final_hop_robots = (
                hops[-1]["headers"].get("x-robots-tag")
                if hops and isinstance(hops[-1].get("headers"), dict)
                else None
            )
            if isinstance(final_hop_robots, str) and final_hop_robots:
                dep_entry["robots"] = final_hop_robots
            elif robots_value and final_path == route_path:
                dep_entry["robots"] = robots_value
            if (
                final_status in REDIRECT_STATUSES
                and safe_headers.get("location", "").startswith("/")
                and final_path == route_path
                and error_code != "external_redirect_blocked"
            ):
                dep_entry["location"] = safe_headers["location"]
            if dom_html is not None and state == "captured":
                dep_entry["html"] = dom_html
            if dep_entry:
                _merge_deployment_entry(
                    deployment, final_path, dep_entry, is_direct=(final_path == route_path)
                )

            console = _validate_count_map(
                item.get("console"), ALLOWED_CONSOLE_KEYS, include_console_total=True
            )
            network = _validate_count_map(item.get("network"), ALLOWED_NETWORK_KEYS)
            comparison = compare_first_html_vs_dom(
                canonical_origin + final_path, first_html, dom_html
            )
            page_records.append(
                {
                    "path": route_path,
                    "final_path": final_path,
                    "state": state,
                    "error_code": error_code,
                    "http_error": isinstance(final_status, int) and final_status >= 400,
                    "captured_at": page_ts,
                    "status": final_status,
                    "headers": safe_headers,
                    "redacted_header_count": int(header_flags.get("redacted_header_count", 0)),
                    "redirect_chain": hops,
                    "first_html_vs_dom": comparison,
                    "console": console,
                    "network": network,
                }
            )

        source_kind = "import_capture_json"
        output_device = imported_device
        output_captured_at = captured_at_bundle
    else:
        if len(data) > limits["max_pages"]:
            raise ValueError("Imported deployment map exceeds max_pages")
        validate_deployment_payload(data, limits["max_total_bytes"])
        for route_path, row in data.items():
            dom_html = _validate_html_field(row.get("html"), limits["max_html_bytes"])
            deployment[route_path] = dict(row)
            status = row.get("status")
            safe_headers: dict[str, str] = {}
            if "robots" in row:
                safe_headers["x-robots-tag"] = _clean_header_text(row["robots"])
            if "location" in row:
                safe_headers["location"] = row["location"]
            hop_entry: dict[str, object] = {
                "path": route_path,
                "status": status,
                "headers": safe_headers,
                "had_query": False,
                "redacted_header_count": 0,
            }
            if "location" in row:
                hop_entry["location"] = row["location"]
            page_records.append(
                {
                    "path": route_path,
                    "final_path": route_path,
                    "state": "captured",
                    "error_code": None,
                    "http_error": isinstance(status, int) and status >= 400,
                    "captured_at": None,
                    "status": status,
                    "headers": safe_headers,
                    "redacted_header_count": 0,
                    "redirect_chain": [hop_entry],
                    "first_html_vs_dom": compare_first_html_vs_dom(
                        canonical_origin + route_path, None, dom_html
                    ),
                    "console": None,
                    "network": None,
                }
            )
        source_kind = "import_deployment_json"
        output_device = device
        output_captured_at = None

    validate_deployment_payload(deployment, limits["max_total_bytes"])
    diagnostics: dict[str, object] = {
        "schema_version": SCHEMA_VERSION,
        "source": source_kind,
        "origin": canonical_origin,
        "device": output_device,
        "viewport": None,
        "started_at": started_at,
        "finished_at": _utc_now(),
        "captured_at": output_captured_at,
        "limits": limits,
        "summary": _build_summary(page_records),
        "pages": page_records,
        "scope": (
            "Imported local capture diagnostics only. Headers, console messages, "
            "query strings, and error details are redacted."
        ),
    }
    return deployment, diagnostics


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--origin",
        required=True,
        help="Explicit loopback http origin (e.g. http://127.0.0.1:4173)",
    )
    parser.add_argument(
        "--path",
        dest="paths",
        action="append",
        default=[],
        help="Same-origin path starting with / (repeatable)",
    )
    parser.add_argument(
        "--paths-file",
        type=Path,
        help="Local UTF-8 file listing one same-origin path per line",
    )
    parser.add_argument(
        "--import-json",
        type=Path,
        help="Import already captured JSON without Playwright",
    )
    parser.add_argument(
        "--device",
        choices=tuple(DEVICES),
        default="desktop",
        help="Viewport profile for capture (default: desktop)",
    )
    parser.add_argument(
        "--wait-until",
        choices=("load", "domcontentloaded", "networkidle"),
        default=None,
        help="Playwright wait condition (default: load; browser capture only)",
    )
    parser.add_argument(
        "--deployment-out",
        type=Path,
        required=True,
        help="Output path for gsc_deployment.py-compatible JSON",
    )
    parser.add_argument(
        "--diagnostics-out",
        type=Path,
        required=True,
        help="Output path for separate redacted diagnostics JSON",
    )
    parser.add_argument(
        "--screenshot-dir",
        type=Path,
        help="Optional directory for viewport PNG screenshots (browser capture only)",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow overwriting existing regular output files (never follows symlinks)",
    )
    parser.add_argument("--settle-ms", type=int, default=0)
    parser.add_argument("--timeout-ms", type=int, default=DEFAULT_TIMEOUT_MS)
    parser.add_argument("--total-timeout-s", type=int, default=DEFAULT_TOTAL_TIMEOUT_S)
    parser.add_argument("--max-pages", type=int, default=DEFAULT_MAX_PAGES)
    parser.add_argument("--max-redirects", type=int, default=DEFAULT_MAX_REDIRECTS)
    parser.add_argument("--max-html-bytes", type=int, default=DEFAULT_MAX_HTML_BYTES)
    parser.add_argument("--max-total-bytes", type=int, default=DEFAULT_MAX_TOTAL_BYTES)
    parser.add_argument("--max-requests-per-page", type=int, default=DEFAULT_MAX_REQUESTS_PER_PAGE)
    parser.add_argument("--max-screenshot-bytes", type=int, default=DEFAULT_MAX_SCREENSHOT_BYTES)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    dep_resolved = args.deployment_out.resolve(strict=False)
    diag_resolved = args.diagnostics_out.resolve(strict=False)
    if dep_resolved == diag_resolved:
        parser.error("--deployment-out and --diagnostics-out must be different files.")

    try:
        _check_output_path(args.deployment_out, args.overwrite)
        _check_output_path(args.diagnostics_out, args.overwrite)
        if args.import_json is not None:
            if args.settle_ms or args.paths or args.paths_file is not None or args.screenshot_dir is not None or args.wait_until is not None:
                parser.error(
                    "--import-json cannot be combined with --path, --paths-file, "
                    "--screenshot-dir, or --wait-until."
                )
            deployment, diagnostics = import_captured_json(
                args.import_json,
                args.origin,
                device=args.device,
                timeout_ms=args.timeout_ms,
                total_timeout_s=args.total_timeout_s,
                max_pages=args.max_pages,
                max_redirects=args.max_redirects,
                max_html_bytes=args.max_html_bytes,
                max_total_bytes=args.max_total_bytes,
                max_requests_per_page=args.max_requests_per_page,
                max_screenshot_bytes=args.max_screenshot_bytes,
            )
        else:
            if not _is_bounded_nonneg_int(args.max_pages, 1, HARD_MAX_PAGES):
                raise ValueError("Invalid limit: max_pages")
            collected_paths = list(args.paths)
            if args.paths_file is not None:
                collected_paths.extend(_read_paths_file(args.paths_file, args.max_pages))
            deployment, diagnostics = capture_pages(
                args.origin,
                collected_paths,
                device=args.device,
                wait_until=args.wait_until or "load",
                settle_ms=args.settle_ms,
                timeout_ms=args.timeout_ms,
                total_timeout_s=args.total_timeout_s,
                max_pages=args.max_pages,
                max_redirects=args.max_redirects,
                max_html_bytes=args.max_html_bytes,
                max_total_bytes=args.max_total_bytes,
                max_requests_per_page=args.max_requests_per_page,
                screenshot_dir=args.screenshot_dir,
                max_screenshot_bytes=args.max_screenshot_bytes,
            )
        _write_json_safe(
            args.deployment_out,
            deployment,
            args.max_total_bytes,
            overwrite=args.overwrite,
        )
        _write_json_safe(
            args.diagnostics_out,
            diagnostics,
            MAX_IMPORT_BYTES,
            overwrite=args.overwrite,
        )
    except RuntimeError as exc:
        if str(exc) == "playwright_unavailable":
            print(
                "Playwright is not installed. Install optional Playwright separately "
                "or use --import-json with already captured evidence.",
                file=sys.stderr,
            )
            return 2
        print("Capture failed unexpectedly.", file=sys.stderr)
        return 2
    except (OSError, ValueError, TypeError, json.JSONDecodeError, RecursionError):
        parser.error("Check loopback origin, same-origin paths, limits, import JSON, and output paths.")

    summary = diagnostics["summary"]
    print(
        json.dumps(
            {
                "schema_version": SCHEMA_VERSION,
                "source": diagnostics["source"],
                "device": diagnostics["device"],
                "summary": summary,
            },
            allow_nan=False,
        )
    )
    return 1 if summary["failed_routes"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
