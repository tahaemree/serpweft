"""Local reports from trusted aggregate exports."""
import argparse
import json
import statistics
import random
import re
from pathlib import Path


def cohort(data):
    if not re.fullmatch("[0-9a-f]{7,64}", data["commit"]) or data["days"] not in (7, 14, 28):
        raise ValueError
    pairs = data["pairs"]
    if not pairs or any(len(p) != 2 for p in pairs):
        raise ValueError
    ids = [page for pair in pairs for page in pair]
    if len(ids) != len(set(ids)) or len(ids) > 2000:
        raise ValueError
    reasons = set()
    differences = []
    if data.get("overlap") is not False:
        reasons.add("overlap_or_unknown")
    if len(pairs) < 10:
        reasons.add("small_sample")
    for pair in pairs:
        rows = [data["pages"].get(page) for page in pair]
        if any(not row or len(row) != 3 or None in row for row in rows):
            reasons.add("missing_window")
            continue
        if any(type(x) is not int or not 0 <= x <= 10**12 for row in rows for x in row):
            raise ValueError
        (a,b,c),(x,y,z) = rows
        if min(a,b,x,y) < 20:
            reasons.add("low_volume")
        if abs(b/max(a,1) - y/max(x,1)) > .1:
            reasons.add("pretrend")
        if max(b,y) > 2 * min(b,y):
            reasons.add("poor_match")
        differences.append((c-b)-(z-y))
    report = dict(commit=data["commit"], days=data["days"], pairs=len(pairs),
                  status="inconclusive", reasons=sorted(reasons))
    if reasons:
        return report
    rng = random.Random(42)
    n = len(pairs)
    effect = statistics.mean(differences)
    samples = sorted(statistics.mean(rng.choices(differences, k=n)) for _ in range(2000))
    low, high = samples[49], samples[1949]
    report.update(clicks_per_pair=effect, bootstrap95=[low, high])
    if low > 0 or high < 0:
        report["status"] = "positive" if effect > 0 else "negative"
    else:
        report["reasons"] = ["interval_includes_zero"]
    return report


def routes(data):
    inventory = set(data["files"])
    framework = data["framework"]
    if framework not in ("next", "nuxt", "astro", "react", "laravel", "wordpress", "flutter"):
        raise ValueError
    if any(not re.fullmatch(r"[\w./\[\]()-]{1,300}", f) or f.startswith("/") or ".." in f.split("/")
           for f in inventory):
        raise ValueError
    known = {}
    for url, build in data["pages"].items():
        from urllib.parse import urlsplit
        parsed = urlsplit(url)
        if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.query or parsed.fragment or parsed.username:
            raise ValueError
        slug = parsed.path.strip("/")
        explicit = data.get("manifest", {}).get(url)
        if explicit is not None:
            if explicit not in inventory:
                raise ValueError
            known[url] = explicit
            continue
        if slug and not re.fullmatch(r"[\w-]+(?:/[\w-]+)*", slug):
            continue
        base = slug + "/" if slug else ""
        paths = []
        if framework == "next":
            paths = [root + s + "." + ext for root in ("", "src/") for ext in ("tsx","jsx","ts","js")
                     for s in ("app/"+base+"page","pages/"+(slug or "index"),"pages/"+base+"index")]
        elif framework in ("nuxt", "astro"):
            root, end = ("pages/", ".vue") if framework == "nuxt" else ("src/pages/", ".astro")
            paths = [root + s + end for s in (slug or "index", base+"index")]
        matches = inventory.intersection(paths)
        if len(matches) == 1:
            known[url] = matches.pop()
    if len(set(data["pages"].values())) != len(data["pages"]):
        raise ValueError
    return {"by_url": known, "sources": {data["pages"][u]: f for u,f in known.items()},
            "unknown": sorted(data["pages"].keys() - known.keys())}


def analytics(data):
    from datetime import date
    from urllib.parse import urlsplit
    import math
    origin = data["origin"]
    host = urlsplit(origin)
    if not host.hostname or origin != "https://" + host.hostname:
        raise ValueError
    if date.fromisoformat(data["start"]) > date.fromisoformat(data["end"]):
        raise ValueError
    pages = {}
    skipped = 0
    for path, sessions, events in data["rows"]:
        if not path.startswith("/") or path.startswith("//") or any(c in path for c in "?#\\\\") or not path.isprintable():
            skipped += 1
            continue
        if (origin+path in pages or type(sessions) is not int or sessions < 0
                or type(events) not in (float,int) or events < 0 or not math.isfinite(events)):
            raise ValueError
        pages[origin+path] = {"sessions": sessions, "key_events": events,
                              "events_per_session": events/sessions if sessions else None}
    return dict(start=data["start"], end=data["end"], pages=pages, skipped=skipped,
                coverage=data.get("coverage","unknown"), channel="Organic Search")


def fetch_analytics(data, service, prop):
    from urllib.parse import urlsplit
    analytics(dict(data, rows=[]))
    if not re.fullmatch("[1-9][0-9]{0,19}", prop):
        raise ValueError
    body = {"dateRanges":[{"startDate":data["start"],"endDate":data["end"]}],
            "dimensions":[{"name":"landingPage"}],
            "metrics":[{"name":"sessions"},{"name":"keyEvents"}],
            "dimensionFilter":{"andGroup":{"expressions":[
                {"filter":{"fieldName":key,"stringFilter":{"matchType":"EXACT","value":value}}}
                for key,value in [("hostName",urlsplit(data["origin"]).hostname),
                                  ("sessionDefaultChannelGroup","Organic Search")]]}},
            "limit":"25000"}
    response = service.properties().runReport(property="properties/"+prop, body=body).execute()
    rows = [(r["dimensionValues"][0]["value"],int(r["metricValues"][0]["value"]),
             float(r["metricValues"][1]["value"])) for r in response.get("rows",[])]
    meta = response.get("metadata",{})
    return analytics(dict(data, rows=rows, coverage={
        "capped":response.get("rowCount",0)>len(rows),
        "thresholded":meta.get("subjectToThresholding"),
        "other":meta.get("dataLossFromOtherRow"), "timezone":meta.get("timeZone")}))


def analytics_live(data):
    import os
    from google.oauth2.service_account import Credentials
    from googleapiclient.discovery import build
    try:
        creds = Credentials.from_service_account_file(os.environ["SERPWEFT_GA_KEY"],
                    scopes=["https://www.googleapis.com/auth/analytics.readonly"])
        service = build("analyticsdata","v1beta",credentials=creds, static_discovery=True)
        return fetch_analytics(data,service,os.environ["SERPWEFT_GA_PROPERTY"])
    except Exception:
        raise SystemExit("Check the separate Analytics reader, property and report settings.") from None


def bulk(data):
    import csv
    from datetime import date
    from gsc_verify import normalize_url
    routes = {normalize_url(k):v for k,v in data["pages"].items()}
    if len(routes) != len(data["pages"]) or len(set(routes.values())) != len(routes):
        raise ValueError
    end = date.fromisoformat(data["through"])
    total = missed = count = 0
    weights = {}
    with open(data["csv"], encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["url","clicks"]:
            raise ValueError
        for row in reader:
            clicks = int(row["clicks"])
            if clicks < 0 or None in row:
                raise ValueError
            total += clicks
            count += 1
            name = routes.get(normalize_url(row["url"]))
            if name is None:
                missed += clicks
            else:
                weights[name] = weights.get(name,0) + clicks
    if total <= missed:
        raise ValueError
    return dict(weights=weights, through=end.isoformat(), returned_clicks=total,
                unmatched_clicks=missed, rows=count, capped=data.get("capped"), source="bulk")


def alerts(data):
    from datetime import date, timedelta
    today = date.fromisoformat(data["through"])
    clicks = [data["clicks"].get((today-timedelta(days=7*i)).isoformat()) for i in range(5)]
    if any(x is not None and (type(x) is not int or x < 0) for x in clicks):
        raise ValueError
    signals = []
    baseline = None if None in clicks[1:] else statistics.median(clicks[1:])
    if None in clicks or baseline < 20:
        signals.append("insufficient_history")
    elif clicks[0] <= .7 * baseline and baseline-clicks[0] >= 10:
        signals.append("traffic_drop")
    if "review" in data:
        blocking = data["review"]["blocking"]
        if type(blocking) is not int or blocking < 0:
            raise ValueError
        if blocking:
            signals.append("blocking_regression")
    return dict(through=today.isoformat(), alerts=signals, baseline=baseline, clicks=clicks[0])


def review(data):
    """Bind the current comparison to a host-supplied revision and one exact route."""
    from tempfile import TemporaryDirectory
    from gsc_verify import analyze
    if not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", data["commit"]) or not data["page"]:
        raise ValueError
    options = dict(data.get("options", {}))
    if options.keys() - {"url-style","sitemap","headers","deployment","redirects","policy",
                         "weights","sources","max-risk-share","max-affected","profile"}:
        raise ValueError
    options.setdefault("profile","balanced")
    options.update({k:data[k] for k in ("base","before","after")})
    with TemporaryDirectory() as tmp:
        args = ["--"+k+"="+str(v) for k,v in options.items()]
        args.append("--graph="+str(Path(tmp)/"graph.json"))
        if "sitemap" in options:
            args.append("--sitemap-coverage")
        result, _ = analyze(args, data["page"])
    result["commit"] = data["commit"]
    result["profile"] = options["profile"]
    return result


def evidence(report, commit, page):
    import hashlib
    if (not commit or not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}",commit)
            or report["commit"] != commit or report["focus"]["url"] != page):
        raise ValueError
    findings = report["regressions"]
    if (type(report["blocking"]) is not int or
            report["blocking"] != sum(r["level"] == "error" for r in findings)):
        raise ValueError
    codes = sorted({r["code"] for r in findings if r.get("file") == report["focus"]["file"]})
    if any(not re.fullmatch("[a-z0-9_]{1,100}", c) for c in codes):
        raise ValueError
    raw = json.dumps(report,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    observed = report["evidence"]
    gaps = [k for k in ("status_observed","render_observed") if observed[k] < observed["routes"]]
    return dict(commit=commit, review_sha256=hashlib.sha256(raw).hexdigest(),
                blocking=report["blocking"], page_codes=codes[:20], incomplete=gaps)


COMMANDS = {"review": review, "alerts": alerts, "bulk": bulk, "analytics": analytics, "analytics-live": analytics_live, "cohort": cohort, "routes": routes}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=COMMANDS)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        report = COMMANDS[args.operation](json.loads(args.input.read_text(encoding="utf-8-sig")))
        print(json.dumps(report, allow_nan=False))
    except (ValueError, TypeError, KeyError, AttributeError, OSError, OverflowError, IndexError, RecursionError):
        parser.error("Check private input format and required fields.")
    if args.operation == "review" and report["blocking"]:
        raise SystemExit(1)
