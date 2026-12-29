"""Repeat a two-device fixture at scale without accessing any website."""

import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gsc_evidence import render_inbox


def main(n=1000):
    source = json.loads((ROOT / "examples/render-review.json").read_bytes())
    samples = source.pop("captures")
    url, page = next(iter(source["crawl"]["pages"].items()))
    source["crawl"]["pages"] = {url + str(i): page for i in range(n)}
    source["run_id"] = "scale"
    with tempfile.TemporaryDirectory() as tmp:
        for start in range(0, n, 100):
            rows = [
                dict(sample, url=url + str(i))
                for i in range(start, min(n, start + 100))
                for sample in samples
            ]
            (Path(tmp) / f"{start}.json").write_text(
                json.dumps({"run_id": "scale", "captures": rows})
            )
        start = time.perf_counter()
        report = render_inbox(source, Path(tmp))
        assert not report["missing_count"] and len(report["rows"]) == 2 * n
        print(
            json.dumps(
                {
                    "simulated": True,
                    "pages": n,
                    "captures": 2 * n,
                    "chunks": len(report["chunks"]),
                    "seconds": round(time.perf_counter() - start, 3),
                }
            )
        )


if __name__ == "__main__":
    main()
