## Verify crawl capacity and replay controlled regressions

Run `python scripts/benchmark14.py` from a checkout to replay five mutations on 200 synthetic targets and checkpoint 10k and 100k page trees. Network and sleeps are mocked. A full queue now reports truncation only if a new URL was actually omitted. Older full checkpoints remain conservative.
