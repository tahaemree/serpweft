"""Offline mutation study. Provide a directory of SHA-256 named HTML documents."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from gsc_page import inspect_markup

CASES = [
    ("noindex",'<meta name="robots" content="noindex">'),
    ("meta_refresh_instant",'<meta http-equiv="refresh" content="0; url=/">'),
    ("meta_refresh_review",'<meta http-equiv="refresh" content="5; url=/">'),
    ("multiple_canonicals",'<link rel="canonical" href="/a"><link rel="canonical" href="/b">'),
    ("hreflang_invalid",'<link rel="alternate" hreflang="!" href="https://example.org/en">'),
    ("hreflang_relative",'<link rel="alternate" hreflang="en-GB" href="/gb/">'),
    ("invalid_json_ld",'<script type="application/ld+json">{</script>'),
    ("images_without_alt",'<img src="/x.png">'),
    ("h1",'<h1>One</h1><h1>Two</h1>'),
    ("titles",'<title>One</title><title>Two</title>'),
    ("descriptions",'<meta name="description" content="A"><meta name="description" content="B">'),
    ("noindex",'<meta name="googlebot" content="none">'),
    ("canonical",'<link rel="canonical" href="/a"><link rel="canonical" href="/b">'),
]


def evaluate(path):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=path.name:
        raise ValueError("Sample digest mismatch")
    body = raw.decode("utf-8-sig")
    def inspect(html):
        report = inspect_markup("https://example.org/", html, True, full_metadata=True)[0]
        return report["counts"], {item["code"] for item in report["findings"]}
    counts, existing = inspect(body)
    result = {}
    for code,tag in CASES:
        if code in existing or code in result:
            continue
        current, flags = inspect(tag+body)
        result[code] = current[code]>counts[code] if code in counts else code in flags
        if len(result)==10:
            break
    return dict(sha256=path.name, results=result, missing_alt="missing_alt" in existing)


if __name__=="__main__":
    folder = Path(sys.argv[1])
    names = sorted(p for p in folder.iterdir() if len(p.name)==64 and p.is_file() and not p.is_symlink())
    if not names:
        raise ValueError("Supply hash-named files")
    with ProcessPoolExecutor(max_workers=3) as pool:
        rows=list(pool.map(evaluate,names,chunksize=4))
    attempted = Counter(k for row in rows for k in row["results"])
    detected = Counter(k for row in rows for k,v in row["results"].items() if v)
    print(json.dumps(dict(samples=len(rows),attempted=attempted,detected=detected,rows=rows)))
