# Measuring a change

Keep exports private. Freeze pairs before viewing post-release outcomes. Use one property, template family, locale, device and search type per study. Select similar unchanged controls outside the changed template. Expand prefixes to exact disjoint URL lists. Record the deployed SHA and track rollback as another release with its own date and commit. Set overlap false only after checking other releases, including shared layouts.

```json
{"commit":"deadbee","days":14,"overlap":false,"pairs":[["/a","/b"]],"pages":{"/a":[90,100,120],"/b":[90,100,107]}}
```

Each row holds clicks for three consecutive equal final windows (7, 14 or 28 days each), two before and one after, excluding launch day. Use null for missing data. This one-pair example returns small_sample. Require 10–1000 independent pairs, at least 20 clicks in each earlier window, baseline counts within a factor of two and prior growth within 10 percentage points.

The mean of treated minus control changes in clicks uses a seeded 2,000-resample percentile interval across pairs. These are heuristic screening thresholds. Shared shocks, selection bias and correlated pages can invalidate the interval. Interpret as observational evidence only. Never pool overlapping follow-ups as independent studies.
