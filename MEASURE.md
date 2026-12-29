# Measuring a change

Keep exports private. Freeze pairs and predeclare `primary_metric` before viewing post-release outcomes. Use one property, template family, locale, device and search type per study. Select similar unchanged controls outside the changed template. Expand prefixes to exact disjoint URL lists. Record the deployed SHA and track rollback as another release with its own date and commit. Set `overlap` to JSON `false` only after checking other releases, including shared layouts.

```json
{"commit":"deadbee","days":14,"overlap":false,"primary_metric":"relative","pairs":[["/a","/b"]],"pages":{"/a":[90,100,120],"/b":[90,100,107]}}
```

Run locally with:

```text
python gsc_ops.py cohort study.json
```

Each row holds integer clicks (`0` to `10^12`) for three consecutive equal final windows (`7`, `14` or `28` days each), two before and one after, excluding launch day. Use `null` for missing data. The one-pair example above returns `status: "inconclusive"` with `reasons: ["small_sample"]`. Require 10–1000 disjoint pairs, at least 20 clicks in each earlier window, baseline counts within a factor of two and prior growth within 10 percentage points.

## Primary metric and paired bootstrap

- `primary_metric` is optional and defaults to `"relative"`. Accepted values are `"relative"` and `"absolute"`; any other value (including `null`) raises `ValueError`.
- `"relative"` (default) measures treated minus control growth in percentage points using an exact integer numerator: `100.0 * ((c - b) * y - (z - y) * b) / (b * y)`. Matched growth rates on unequal or equal bases—such as `200->220` vs `100->110`, `100->110` vs `200->220`, or `100->110` vs `100->110`—produce `0.0` pp and remain `inconclusive` (`interval_includes_zero`).
- `"absolute"` measures treated minus control click change per pair: `(c - b) - (z - y)`.
- When screening passes, both metrics receive paired 2,000-resample percentile 95% bootstrap intervals (`random.Random(42)`, indices `49` and `1949`) drawn from the same resampled pair indices, reported under `metrics.relative` (`unit: "percentage_points"`) and `metrics.absolute` (`unit: "clicks_per_pair"`).
- Legacy fields are preserved: `commit`, `days`, `pairs`, `status`, and `reasons` are always returned; `clicks_per_pair` and `bootstrap95` are still returned when screening passes and keep their legacy absolute click-change meaning (never overwritten with percentage points).
- Only the predeclared `primary_metric` sets top-level `status` (`"positive"` if CI low > 0, `"negative"` if CI high < 0, otherwise `"inconclusive"` with `reasons: ["interval_includes_zero"]`). When screening fails, `clicks_per_pair`, `bootstrap95`, and `metrics` are omitted and `status` stays `"inconclusive"`.

## Exclusions, missing data and overlap

- `overlap_status` reports `"clear"` only for JSON `false`, `"overlapping"` for JSON `true`, and `"unknown"` for anything else (omitted, `null`, `0`, or `"false"`). Any non-`"clear"` value adds `"overlap_or_unknown"` to `reasons` and blocks conclusions.
- Absent page keys, `null` rows, empty or wrong-length rows, and rows containing `null` trigger `"missing_window"`. `missing` breaks down `pairs`, `missing_pages`, and `incomplete_windows`. Missing windows are not imputed because click bounds are unknown, and failing pairs are never silently dropped to declare a winner.
- `eligible_pairs + excluded_pairs == pairs`. `excluded_reasons` counts how many pairs triggered each per-pair reason (`missing_window`, `low_volume`, `pretrend`, `poor_match`). A single pair can trigger multiple reasons, so `excluded_reasons` values may sum above `excluded_pairs`. Study-level gates (`overlap_or_unknown`, `small_sample`) appear only in `reasons`.

## Sensitivity

`sensitivity` is always returned with `screening_passed` indicating whether all study and per-pair gates passed:

- `eligible_pairs`, `complete_pairs`, `complete_relative_pairs` (complete pairs with both baselines > 0), `zero_baseline_pairs`, and `baseline_ratio_max` (max baseline ratio across complete pairs with positive baselines, or `null`).
- For both `relative` and `absolute`: `eligible_mean`, `eligible_median`, `eligible_trimmed_mean` (10%, dropping at least 1 pair per tail when `n >= 3`), `eligible_leave_one_out` (`[min, max]` mean after dropping one pair when `n >= 2`), `complete_mean`, `complete_median`, and `exclusion_shift` (`eligible_mean - complete_mean`).
- When `screening_passed` is `true`: `metrics_agree` (whether relative and absolute verdicts match) and `leave_one_out_crosses_zero` (whether the `primary_metric` leave-one-out range includes `0`).

## Limitations

- These are heuristic screening thresholds, not proof of causality.
- Pre-trend screening uses integer cross-products. Exactly ten percentage points is eligible.
- Relative growth is sensitive to small baselines and undefined when either baseline is zero (those pairs are flagged by `low_volume` and counted in `zero_baseline_pairs` for complete-pair relative summaries).
- Sensitivity summaries on blocked studies (`screening_passed: false`) are descriptive only and carry no bootstrap intervals.
- Bootstrap intervals assume independent pairs. Shared shocks, selection bias, seasonality, undetected release overlap, and correlated pages can invalidate the interval. Interpret as observational evidence only. Never pool overlapping follow-ups as independent studies.

Use `status` to read the prespecified metric. Use `decision` for automation. It stays inconclusive if the intervals disagree on direction or dropping one pair can change the sign.

### Comparable changes

Set `GSC_EXPERIMENTS_DIR` to your private history and run `serpweft-ops lessons input.json` with `{"site_url":"sc-domain:example.org","page":"https://example.org/product/1","kind":"title","days":28}`. The MCP preview includes the same summary. At most 50 recent same-kind records on the same host and first path component are considered. A path is an approximation of a template. Rollbacks and same-page or template overlaps are excluded. Review click deltas separately from CTR uncertainty and site-relative percentage points. No model training or automatic edits.

## Secondary business outcomes

Run `serpweft-ops outcomes examples/outcomes.json`. Use final organic-search key event counts and revenue in integer minor units of one currency for the same property, device, locale, attribution definition, timezone, registered revision and date windows. Confirm no overlapping releases. For each pair, subtract the control from the treatment and compare post against pre2. A second comparison of pre2 against pre1 checks pre-trends. Five complete pairs and no missing observations are required for intervals. Interpret intervals as exploratory. Page dependence, exchange rates and attribution changes can bias results. Do not substitute these metrics for the preregistered primary outcome.

### Shared templates and repeated observations

Before collecting outcomes, declare `clusters` mapping every treated and control URL in the study to an independent group ID, for example a shared template family. Keep this assignment alongside the signed registration. Register clusters inside the study before computing its digest. External assignments must exactly match the registration. Re-register legacy unbound analyses as new studies without backdating. Both members of a pair must share an ID. Run `serpweft-ops outcomes` as before. The estimator averages paired differences inside groups and gives each group equal weight. The placebo uses the same units. Results report `pairs` and `units` separately. Below five complete independent units, or with missing pairs, intervals are withheld. A shared campaign or seasonal shock can still bias these estimates. Never infer causality from this secondary report. Omitting clusters retains the original assumption of independent pairs.

## Secondary signals

For each pre-registered 7, 14 or 28 day horizon, extend examples/outcomes.json with optional crm and gsc exports. Both require authorized and complete true and matching site_url, windows, study_digest, commit, device and locale. The crm channel must be Organic Search. Supply qualified_leads per page and period (pre1, pre2, post). For gsc supply clicks and the registered search_type. Missing pairs reduce coverage. Keep each signal separate from the primary estimate.

For `serpweft-ops value` add ai_referrals with authorized and complete true, matching timezone, previous and current periods with start, end and pages indexed by absolute landing URL. Supply ai_sessions and all_sessions from the same all-channel aggregate. A zero denominator gives a null share. Compare shares in percentage points. Do not attribute organic sales to AI answers or mix currencies. Use aggregate data without individual leads.

Analyze accepts a path map like examples/impact.json. All pairs must share property, timezone, device, locale and equal-length settled windows. The impression component uses the prior CTR. The residual is the CTR component at current impressions. Zero impressions leave both unknown. Exposed clicks use the larger observed window. P0 requests an index intent check before editing. Confirmed exclusions do not trigger P0.
