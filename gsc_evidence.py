"""Bounded local evidence. MCP consumers never open caller-supplied paths."""
import hashlib
import json
from collections import Counter
from pathlib import Path

from gsc_page import inspect_markup, normalize_url


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def read_html(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular local file")
    with path.open("rb") as file:
        raw = file.read(8_000_001)
    if not raw.strip() or len(raw) > 8_000_000:
        raise ValueError("Expected 1 to 8000000 bytes")
    return raw


def page_summary(data):
    raw = read_html(data["path"])
    url = normalize_url(data["page_url"])
    report, _ = inspect_markup(url, raw.decode("utf-8-sig"))
    summary = dict(schema="page/1", page_url=url, sha256=hashlib.sha256(raw).hexdigest(),
                   counts=report["counts"],
                   codes=dict(Counter(x["code"] for x in report["findings"])))
    return dict(summary=summary, summary_sha256=digest(summary))


def unpack(summary, expected, url):
    import re
    if (not isinstance(summary, dict) or set(summary) != {"schema","page_url","sha256","counts","codes"}
            or summary["schema"] != "page/1" or summary["page_url"] != normalize_url(url)
            or not re.fullmatch("[0-9a-f]{64}", summary["sha256"])
            or len(json.dumps(summary)) > 16384 or digest(summary) != expected):
        raise ValueError("Invalid summary")
    for group in (summary["counts"], summary["codes"]):
        if not isinstance(group, dict) or any(
            not re.fullmatch("[a-z0-9_]{1,80}", k) or type(v) is not int or not 0 <= v <= 8000000
            for k, v in group.items()
        ):
            raise ValueError("Invalid counts")
    return dict(counts=summary["counts"], sha256=summary["sha256"],
                findings=[dict(code=k, occurrences=v) for k,v in sorted(summary["codes"].items())],
                scope="Supplied summary. Verify its digest independently before use.")

def devices(data):
    import re
    from gsc_capture import capture_pages, compare_first_html_vs_dom, validate_origin

    origin = validate_origin(data["origin"])[0]
    paths = data["paths"]
    if (not re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", data["commit"])
            or not paths or not isinstance(paths, list) or len(paths) != len(set(paths))):
        raise ValueError("Expected a commit and distinct routes")
    rows = {path: {"path": path, "missing": []} for path in paths}
    desktop = {}
    for device in ("desktop", "mobile"):
        parsed = {}
        for scripting in (False, True):
            mode = device + ("_rendered" if scripting else "_parsed")
            build, diag = capture_pages(origin, paths, device=device, scripting=scripting,
                                        settle_ms=data.get("settle_ms", 0) if scripting else 0)
            records = {p["path"]: p for p in diag["pages"]}
            for path, row in rows.items():
                record = records.get(path, {})
                body = build.get(path, {}).get("html")
                delta = record.get("first_html_vs_dom") or {}
                if (record.get("state") != "captured" or record.get("status") != 200
                        or record.get("final_path") != path or not body
                        or not delta.get("first_html_sha256")):
                    row["missing"].append(mode)
                    continue
                row[mode] = delta
                if not scripting:
                    parsed[path] = body
                    continue
                if path in parsed:
                    row[device+"_script"] = compare_first_html_vs_dom(
                        origin+path, parsed[path], body)
                    row[device+"_source_changed"] = (
                        row[device+"_parsed"]["first_html_sha256"] != delta["first_html_sha256"])
                if device == "desktop":
                    desktop[path] = body
                elif path in desktop:
                    row["device_diff"] = compare_first_html_vs_dom(origin+path, desktop[path], body)
    return dict(commit=data["commit"], origin=origin, pages=list(rows.values()),
                blocking=sum(bool(r["missing"]) for r in rows.values()))
