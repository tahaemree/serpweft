"""Measure parser reuse, including cache I/O and graph rebuilds."""
import json
import sys
import time
import tempfile
import tracemalloc
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from gsc_verify import scan,ParseCache


def run(n=250):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)/"build"
        root.mkdir()
        for i in range(n):
            (root/f"{i}.html").write_text(f'<title>Item {i}</title><h1>Item {i}</h1><a href="/{(i+1)%n}.html">Next</a>')
        expected=scan(root,"https://example.org/",graph={})
        for phase in ("cold","warm"):
            times=[]
            peaks=[]
            for i in range(10):
                path=Path(tmp)/f"{i}.json"
                tracemalloc.start()
                start=time.perf_counter()
                cache=ParseCache(path)
                result=scan(root,"https://example.org/",cache=cache,graph={})
                cache.save()
                times.append(time.perf_counter()-start)
                peaks.append(tracemalloc.get_traced_memory()[1])
                tracemalloc.stop()
                if result!=expected:
                    raise AssertionError("Cache parity failed")
            print(json.dumps(dict(phase=phase,pages=n,runs=len(times),p95_seconds=max(times),
                                  median_seconds=sum(sorted(times)[4:6])/2,peak_bytes=max(peaks))),flush=True)


if __name__=="__main__":
    run(int(sys.argv[1]) if len(sys.argv)>1 else 250)
