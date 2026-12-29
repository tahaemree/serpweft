"""Offline synthetic crawl and mutation replay. Does not send network traffic."""
import argparse
from email.message import Message
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gsc_live import crawl, observe


def scale(n):
    seen = set()
    headers = Message()
    headers["Content-Type"] = "text/html"

    def fetch(url):
        if url.endswith("robots.txt"):
            return 404, headers, ""
        i = int(url.rsplit("/", 1)[1])
        if i in seen or not 1 <= i <= n:
            raise AssertionError("Unexpected page request")
        seen.add(i)
        links = "".join(f'<a href="/{j}">Item {j}</a>' for j in (2*i, 2*i+1) if j <= n)
        return 200, headers, f"<title>Page {i}</title><h1>Topic {i}</h1>{links}"

    start = time.monotonic()
    with (tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, SERPWEFT_WATCH_HOSTS="example.org",
          SERPWEFT_CRAWL_DB=str(Path(tmp)/"state")), patch("time.sleep", lambda _:None),
          patch("gsc_live.request", fetch)):
        for tick in range(1, n//4999+3):
            report = crawl(dict(authorized=True, host="example.org", seeds=["https://example.org/1"],
                                budget=5000, depth=30, run_id="bench"))
            if not report["pending"]:
                break
            del report
        if (report["incomplete"] or len(seen) != n or len(report["pages"]) != n
                or sum(len(edges) for edges in report["links"].values()) != n-1):
            raise AssertionError("Incomplete snapshot")
        return dict(pages=n, edges=n-1, ticks=tick, seconds=round(time.monotonic()-start,3),
                    checkpoint_bytes=(Path(tmp)/"state").stat().st_size)


def mutations(n):
    detected = controls = 0
    for i in range(n):
        url = f"https://example.org/page/{i}/"
        target = dict(url=url, title=f"Title {i}", canonical=url, indexable=True)
        body = f'<title>Title {i}</title><link href="{url}" rel="canonical">'
        def check(html):
            return observe(target, fetch=lambda _: (200,Message(),html))
        controls += bool(check(body))
        for change, code in (('<meta name="robots" content="noindex">', "index_intent"),
                             ("<title>Another</title>", "title"),
                             ('<link rel="canonical" href="/x">', "multiple_canonicals"),
                             ('<meta http-equiv="refresh" content="0; URL=/x">',"meta_refresh_instant")):
            detected += int(code in check(change+body))
        detected += int("canonical" in check(body.split("<link")[0]))
    if controls or detected != n*5:
        raise AssertionError((controls, detected, n*5))
    return dict(injected=n*5, detected=detected, stable_controls=n, stable_alerts=controls)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", nargs="+", type=int, default=[10000,100000])
    args = parser.parse_args()
    if not all(1 <= n <= 100000 for n in args.sizes):
        parser.error("Choose sizes in 1..100000")
    print(json.dumps(mutations(200)), flush=True)
    for size in args.sizes:
        print(json.dumps(scale(size)), flush=True)
