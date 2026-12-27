"""Synthetic measurement with no account or third-party packages."""
import json
from pathlib import Path
import sys
import tempfile
import time
import tracemalloc

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gsc_verify import scan


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for i in range(10_000):
            (root / f"{i}.html").write_text(f"<title>Product {i}</title><h1>Product {i}</h1>")
        cache = {}
        tracemalloc.start()
        for phase in ("cold", "warm"):
            start = time.perf_counter()
            pages = scan(root, "https://example.org/", cache=cache)
            print(phase, len(pages), time.perf_counter() - start, tracemalloc.get_traced_memory()[1])
            del pages
            tracemalloc.reset_peak()
        start = time.perf_counter()
        rows = [{"keys": [f"query {i}"], "clicks": i} for i in range(25_000)]
        print("JSON bytes", len(json.dumps(rows)), time.perf_counter() - start, tracemalloc.get_traced_memory()[1])


if __name__ == "__main__":
    main()
