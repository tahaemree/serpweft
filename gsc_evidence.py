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
    delay = data.get("settle_ms", 3750)
    adaptive = "settle_ms" not in data
    for device in ("desktop", "mobile"):
        parsed = {}
        for scripting in (False, True):
            mode = device + ("_rendered" if scripting else "_parsed")
            build, diag = capture_pages(origin, paths, device=device, scripting=scripting,
                                        adaptive=adaptive and scripting, settle_ms=delay if scripting else 0)
            records = {p["path"]: p for p in diag["pages"]}
            for path, row in rows.items():
                record = records.get(path, {})
                body = build.get(path, {}).get("html")
                delta = record.get("first_html_vs_dom") or {}
                if (record.get("state") != "captured" or record.get("status") != 200
                        or record.get("final_path") != path or not body
                        or not delta.get("first_html_sha256")):
                    row["missing"].append(mode)
                    row.setdefault("errors", {})[mode] = record.get("error_code") or "missing_capture"
                    continue
                row[mode] = delta
                if not scripting:
                    parsed[path] = body
                    continue
                timing = record.get("timing", {}).get("early_vs_late", {})
                measured = record.get("timing", {})
                row[device+"_observation_ms"] = measured.get("delay_ms")
                row[device+"_mutations"] = measured.get("mutations")
                row[device+"_settling"] = (
                    "unstable" if measured.get("quiet") is False else
                    "stable" if timing.get("seo_changed") is False else
                    "changed" if timing.get("seo_changed") else "unmeasured")
                row[device+"_late_fields"] = timing.get("changed_fields", [])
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
                settle_ms=delay, adaptive=adaptive,
                blocking=sum(bool(r["missing"]) or bool(r.get("device_diff", {}).get("seo_changed")) or any(
                    r.get(d+"_source_changed") or r.get(d+"_settling") != "stable" or bool({"robots", "canonical", "resolved_canonical", "hreflang"}
                        .intersection(r.get(d+"_script", {}).get("changed_fields", []))) for d in ("desktop","mobile"))
                    for r in rows.values()))

def inventory(data):
    """Resume a local, immutable build scan without retaining raw markup."""
    import sqlite3
    import re
    from contextlib import closing
    from urllib.parse import quote
    from gsc_release import PRODUCER

    root = Path(data["root"]).resolve(strict=True)
    state = Path(data["state"])
    base = normalize_url(data["base"])
    limit = data.get("batch", 500)
    if (not root.is_dir() or state.is_symlink() or state.resolve().is_relative_to(root)
            or type(limit) is not int or not 1 <= limit <= 5000 or not base.endswith("/")
            or not re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", data["commit"])):
        raise ValueError("Invalid inventory configuration")
    files = {}
    for path in sorted(root.rglob("*.html")):
        if path.is_symlink() or not path.resolve().is_relative_to(root) or not path.is_file():
            raise ValueError("Unsafe build path")
        name = path.relative_to(root).as_posix()
        route = name.removesuffix("index.html") if path.name == "index.html" else name
        url = normalize_url(base + quote(route))
        if url in files:
            raise ValueError("Duplicate route")
        files[url] = (name, hashlib.sha256(read_html(path)).hexdigest())
    if not files:
        raise ValueError("Empty build")
    scope = digest([PRODUCER, data["commit"], str(root), base, files])
    if not state.exists():
        state.touch(mode=0o600, exist_ok=False)
    with closing(sqlite3.connect(state)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS inventory_scope (id INTEGER PRIMARY KEY, scope TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS inventory_pages (url TEXT PRIMARY KEY, evidence TEXT)")
        db.execute("INSERT OR IGNORE INTO inventory_scope VALUES (1,?)", (scope,))
        if db.execute("SELECT scope FROM inventory_scope WHERE id=1").fetchone()[0] != scope:
            raise ValueError("Build changed. Use a new inventory.")
        done = set()
        for url, raw in db.execute("SELECT url,evidence FROM inventory_pages"):
            entry = json.loads(raw)
            summary = entry["summary"]
            if (url not in files or summary["page_url"] != url
                    or summary["sha256"] != files[url][1]
                    or digest(summary) != entry["summary_sha256"]):
                raise ValueError("Inventory state does not match build")
            done.add(url)
        batch = []
        from itertools import islice
        for url in islice((u for u in files if u not in done), limit):
            entry = page_summary(dict(path=root/files[url][0], page_url=url))
            if entry["summary"]["sha256"] != files[url][1]:
                raise ValueError("Build changed during scan")
            db.execute("INSERT INTO inventory_pages VALUES (?,?)", (url,json.dumps(entry)))
            batch.append(entry)
        scanned = len(done) + len(batch)
        return dict(total=len(files), scanned=scanned, complete=scanned == len(files),
                    scope=scope, batch=batch)
