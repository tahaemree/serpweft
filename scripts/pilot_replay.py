"""Offline review of archived HTML from public example PRs. Never executes the samples."""

import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gsc_verify import scan, compare


def replay(folder, manifest):
    counts = Counter()
    results = []
    for entry in manifest:
        with TemporaryDirectory() as tmp:

            def sample(key):
                digest = entry[key + "_sha"]
                if len(digest) != 64 or not all(
                    c in "0123456789abcdef" for c in digest
                ):
                    raise ValueError("Bad digest")
                raw = (folder / digest).read_bytes()
                if hashlib.sha256(raw).hexdigest() != digest:
                    raise ValueError("Sample changed")
                return raw.decode("utf-8-sig")

            def audit(html):
                (Path(tmp) / "index.html").write_text(html, encoding="utf8")
                return scan(Path(tmp), "https://example.org/")

            before, after = sample("old"), sample("new")
            original = audit(after)

            def codes(base, candidate):
                return sorted(
                    item["code"] for item in compare(base, candidate)["regressions"]
                )

            natural = codes(audit(before), original)
            controls = codes(original, audit(after))
            hits = []
            for mark, expected in [
                ('<meta name="robots" content="noindex">', "noindex"),
                (
                    '<meta http-equiv="refresh" content="0;url=/elsewhere">',
                    "meta_refresh_instant",
                ),
            ]:
                if expected in original["index.html"]:
                    continue
                counts["injected"] += 1
                if expected in codes(original, audit(mark + after)):
                    hits.append(expected)
                    counts["detected"] += 1
            counts["stable_alerts"] += bool(controls)
            counts["real_with_signal"] += bool(natural)
            results.append(
                dict(
                    repo=entry["repo"], pr=entry["pr"], observed=natural, detected=hits
                )
            )
    return dict(pairs=len(results), counts=dict(counts), results=results)


if __name__ == "__main__":
    print(
        json.dumps(
            replay(
                Path(sys.argv[1]),
                json.loads(Path(sys.argv[2]).read_text(encoding="utf8")),
            ),
            indent=2,
        )
    )
