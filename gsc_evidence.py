"""Bounded local evidence. MCP consumers never open caller-supplied paths."""
import hashlib
import json
from collections import Counter
from pathlib import Path

from gsc_page import inspect_markup, normalize_url


CRITICAL_FIELDS = frozenset({"title", "robots", "canonical", "resolved_canonical", "hreflang", "nofollow", "link_targets"})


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
    critical = data.get("critical", False)
    window = data.get("critical_ms",12500)
    if ("critical_ms" in data and not critical) or type(window) is not int or not 8000<=window<=20000:
        raise ValueError("Set critical_ms only with critical=true, between 8000 and 20000")
    if type(critical) is not bool or (critical and not adaptive):
        raise ValueError("Critical observation requires adaptive timing")
    for device in ("desktop", "mobile"):
        parsed = {}
        for scripting in (False, True):
            mode = device + ("_rendered" if scripting else "_parsed")
            build, diag = capture_pages(origin, paths, device=device, scripting=scripting,
                                        critical=critical, critical_ms=window, adaptive=adaptive and scripting, settle_ms=delay if scripting else 0)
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
                row[device+"_pending_requests"] = measured.get("pending")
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
                settle_ms=delay, adaptive=adaptive, observation_limit_ms=window if critical else 5000 if adaptive else delay,
                blocking=sum(bool(r["missing"]) or bool(r.get("device_diff", {}).get("seo_changed")) or any(
                    r.get(d+"_source_changed") or r.get(d+"_settling") != "stable" or bool(CRITICAL_FIELDS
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

def render_review(data):
    samples = data["captures"]
    if not isinstance(samples, list) or len(samples) > 20000:
        raise ValueError("Use up to 20000 captures")
    return _review(data, samples)


def render_inbox(data, folder):
    import hashlib
    from gsc_release import strict_json

    run = data["run_id"]
    if (
        not isinstance(run, str)
        or not run.strip()
        or data.get("captures")
        or folder.is_symlink()
        or not folder.is_dir()
    ):
        raise ValueError("Supply a run ID and a capture directory")
    files = sorted(folder.glob("*.json"))
    if not 1 <= len(files) <= 100:
        raise ValueError("Use 1 to 100 chunks")
    manifest = {}

    def stream():
        for path in files:
            if (
                path.is_symlink()
                or not path.is_file()
                or path.stat().st_size > 32000000
            ):
                raise ValueError("Expected a regular chunk up to 32 MB")
            raw = path.read_bytes()
            batch = strict_json(raw)
            rows = batch["captures"]
            if (
                batch["run_id"] != run
                or not isinstance(rows, list)
                or not 1 <= len(rows) <= 200
            ):
                raise ValueError("Invalid capture chunk or mismatched run")
            manifest[path.name] = hashlib.sha256(raw).hexdigest()
            yield from rows

    return dict(_review(data, stream(), compact=True), run_id=run, chunks=manifest)


def _review(data, samples, compact=False):
    """Join a scoped crawl to authorized, already rendered captures. No browser or network."""
    from urllib.parse import urlsplit
    from gsc_capture import compare_first_html_vs_dom

    pages = data["crawl"]["pages"]
    if data.get("authorized") is not True or not pages or len(pages) > 10000:
        raise ValueError("Expected an authorized crawl up to 10000 pages")
    scope = data.get("sitemap_scope")
    if scope is not None and (
        not isinstance(scope, list) or not scope or len(scope) != len(set(scope))
        or any(u not in pages or pages[u]["state"] != "observed" for u in scope)
    ):
        raise ValueError("Expected observed sitemap URLs")
    selected = set(scope) if scope is not None else set(pages)
    expected = {
        (url, device)
        for url, page in pages.items()
        if url in selected and page["state"] == "observed"
        for device in ("mobile", "desktop")
    }
    if not expected:
        raise ValueError("No observed pages")
    rows = []
    for capture in samples:
        url, device = capture["url"], capture["device"]
        parts = urlsplit(url)
        if (
            (url, device) not in expected
            or parts.scheme != "https"
            or not parts.hostname
            or parts.username is not None
        ):
            raise ValueError("Duplicate or out of scope capture")
        expected.remove((url, device))
        raw, dom = capture["html"], capture["dom"]
        if any(
            not isinstance(s, str) or not s.strip() or len(s.encode()) > 8000000
            for s in (raw, dom)
        ):
            raise ValueError("Expected nonempty HTML strings")
        delta = compare_first_html_vs_dom(url, raw, dom)
        if pages[url].get("html_sha256") != delta["first_html_sha256"]:
            if compact:
                rows.append(dict(url=url,device=device,state="source_changed",review=True))
                continue
            raise ValueError("Capture source differs from crawl")
        critical = CRITICAL_FIELDS
        summary = {
            k: delta[k]
            for k in ("first_html_sha256", "changed_fields", "added_findings")
        }
        rows.append(
            dict(
                url=url,
                device=device,
                delta=summary if compact else delta,
                review=bool(
                    critical.intersection(delta["changed_fields"])
                    or delta["added_findings"]
                ),
            )
        )
    drift = sum(row.get("state")=="source_changed" for row in rows)
    partial = data["crawl"].get("incomplete") is not False or bool(expected) or bool(drift)
    return dict(
        rows=rows,
        excluded=sorted(set(pages)-selected),
        source_changed=drift, missing_count=len(expected),
        missing_sample=sorted(expected)[:50],
        partial=partial,
        requests=0,
        blocking=int(partial or any(r["review"] for r in rows)),
    )

def intent_audit(data):
    """Compare the main copy on related pages without exporting that copy."""
    from html.parser import HTMLParser
    from urllib.parse import urlsplit
    from itertools import combinations
    import re
    import unicodedata

    class Main(HTMLParser):
        def __init__(self):
            super().__init__()
            self.content = []
            self.sections = []
            self.skip = []
            self.active = False
            self.depth = 0

        def handle_starttag(self, tag, attrs):
            if tag in (
                "script",
                "style",
                "template",
                "noscript",
                "nav",
                "header",
                "footer",
                "dialog",
                "svg",
            ):
                self.skip.append(tag)
            if self.skip:
                return
            if tag == "main":
                self.active = True
            if self.active and tag == "section":
                if not self.depth:
                    self.sections.append([])
                self.depth += 1

        def handle_endtag(self, tag):
            if self.skip:
                if tag == self.skip[-1]:
                    self.skip.pop()
                return
            if tag == "main":
                self.active = False
            elif tag == "section" and self.depth:
                self.depth -= 1

        def handle_data(self, text):
            if self.active and not self.skip:
                self.content.append(text)
                if self.depth:
                    self.sections[-1].append(text)

    def words(text):
        return re.findall(
            r"\w+",
            unicodedata.normalize("NFC", text).casefold().replace("i\u0307", "i"),
        )

    pages = data["pages"]
    if not isinstance(pages, list) or not 1 <= len(pages) <= 200:
        raise ValueError("Compare 1–200 related pages")
    rows = {}
    total = 0
    prepared = {}
    host = urlsplit(pages[0]["url"]).hostname
    for item in pages:
        url = item["url"]
        u = urlsplit(url)
        if (
            not host
            or u.netloc != host
            or u.scheme != "https"
            or u.fragment
            or u.query
            or not u.path
            or url in rows
        ):
            raise ValueError("Supply unique pages on one HTTPS host")
        body = item["html"]
        total += len(body.encode())
        if total > 32000000 or len(body.encode()) > 8000000:
            raise ValueError("Split the comparison")
        doc = Main()
        doc.feed(body)
        doc.close()
        tokens = words(" ".join(doc.content))
        if len(tokens) > 20000:
            raise ValueError("Split long documents")
        groups = [words(" ".join(s)) for s in doc.sections]
        rows[url] = dict(
            words=len(tokens),
            sections=len(groups),
            status="observed" if len(tokens) >= 20 else "insufficient_main",
            query_evidence="queries" in item,
        )
        if len(tokens) < 20:
            continue
        queries = item.get("queries", [])
        if not isinstance(queries, list) or len(queries) > 1000:
            raise ValueError("Limit query evidence")
        prepared[url] = (
            set(zip(*(tokens[n:] for n in range(5)))),
            [tuple(g) for g in groups if len(g) >= 5],
            {" ".join(words(q)) for q in queries if words(q)},
        )
    pairs = []
    for a, b in combinations(sorted(prepared), 2):
        x, left, qa = prepared[a]
        y, right, qb = prepared[b]
        common = len(x & y)
        overlap = common / (len(x) + len(y) - common)
        shared = len(qa & qb)
        if overlap >= 0.65 or shared:
            from collections import Counter

            pairs.append(
                dict(
                    first=a,
                    second=b,
                    overlap=round(overlap, 4),
                    repeated_sections=sum((Counter(left) & Counter(right)).values()),
                    shared_queries=shared,
                    action="check_query_split" if shared else "review_intent",
                )
            )
    pairs.sort(key=lambda r: (-r["shared_queries"], -r["overlap"]))
    return dict(
        pages=rows,
        pairs=pairs[:200],
        remaining=max(0, len(pairs) - 200),
        requests=0,
        partial=len(rows) != len(prepared),
        automatic_redirect=False,
    )
