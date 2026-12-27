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


COMMANDS = {"cohort": cohort, "routes": routes}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=COMMANDS)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        report = COMMANDS[args.operation](json.loads(args.input.read_text(encoding="utf-8-sig")))
        print(json.dumps(report, allow_nan=False))
    except (ValueError, TypeError, KeyError, AttributeError, OSError, OverflowError):
        parser.error("Check private input format and required fields.")
