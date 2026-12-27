# Page-Level Value Reporting (`gsc_value.py`)

`gsc_value.value_report(data)` joins aggregated Google Search Console (GSC) page rows with previous and current GA4 landing page metrics (`gsc_ops.analytics()` output shape), enriching `gsc_opportunities.backlog()`-shaped tasks with conversion changes, optional revenue deltas, alignment checks, and a transparent opt-in business-context ordering.

The function is pure: it reads no files, makes no network calls, does not mutate input data, and uses only the Python 3.11+ standard library.

## Usage

```python
from gsc_value import value_report

report = value_report({
    "order": "business_context",  # optional; defaults to "default"
    "limit": 20,                  # optional positive int
    "gsc": {
        "timezone": "UTC",        # optional; omitted -> null/unknown
        "origin": "https://example.com",  # optional; also checked from row URLs
        "coverage": {"capped": False, "sampled": False},  # optional
        "previous": {
            "start": "2026-10-01",
            "end": "2026-10-28",
            "rows": [
                {"keys": ["https://example.com/pricing"], "clicks": 120, "impressions": 2000, "position": 4.2},
            ],
        },
        "current": {
            "start": "2026-10-29",
            "end": "2026-11-25",
            "rows": [
                {"keys": ["https://example.com/pricing"], "clicks": 90, "impressions": 1900, "position": 5.1},
            ],
        },
    },
    "ga4": {
        "previous": {
            # Exact gsc_ops.analytics() output shape, plus optional currency and per-page revenue.
            "start": "2026-10-01",
            "end": "2026-10-28",
            "channel": "Organic Search",
            "currency": "USD",
            "skipped": 0,
            "coverage": {"capped": False, "thresholded": False, "other": False, "timezone": "UTC"},
            "pages": {
                "https://example.com/pricing": {"sessions": 110, "key_events": 11, "events_per_session": 0.1, "revenue": 550.0},
            },
        },
        "current": {
            "start": "2026-10-29",
            "end": "2026-11-25",
            "channel": "Organic Search",
            "currency": "USD",
            "skipped": 0,
            "coverage": {"capped": False, "thresholded": False, "other": False, "timezone": "UTC"},
            "pages": {
                "https://example.com/pricing": {"sessions": 85, "key_events": 6, "events_per_session": 0.0706, "revenue": 300.0},
            },
        },
    },
    # Optional: output of gsc_opportunities.backlog(...)
    "backlog": [
        {
            "page": "https://example.com/pricing",
            "priority": 1,
            "signals": [{"kind": "click_loss", "check": "Run plan_page_fix and verify query intent.", "evidence": {"lost_clicks": 30}}],
            "verify": ["Map the exact route to source"],
            "action": "verify_source",
        },
    ],
})
```

Once registered in `gsc_ops.py` as `value`, it can be run via `serpweft-ops value input.json`.

## Input Rules

- **No query attribution:** `query`/`queries` keys, GA4 dimensions mentioning `query`, and GSC rows whose `keys` length is not `1` raise `ValueError`.
- **Null means unknown:** Missing pages, zero denominators (`sessions == 0`, `impressions == 0`, `previous == 0`), missing currency for revenue deltas, or misaligned periods produce `null`, never `0`.
- **Recomputed rates:** `ctr`, `events_per_session`, and `revenue_per_session` are recomputed from raw counts/amounts so stale ratios cannot leak into the report.
- **Revenue & currency (optional):** Per-page `revenue` accepts non-negative finite numbers or `null`. `currency` must be a 3-letter uppercase ISO code (e.g. `USD`) or `null`. Cross-period `revenue_change` and `revenue_change_pct` are emitted only when both periods share a single known currency.
- **Strict numbers:** Booleans, negative values, `NaN`, and `Infinity` are rejected so output is safe for `json.dumps(..., allow_nan=False)`.
- **No trailing-slash merging:** `/pricing` and `/pricing/` stay distinct URLs; scheme, hostname, and percent-escape casing are normalized.

## Alignment Checks

Every report checks and exposes `checks`, `aligned`, `mismatches`, and `warnings`:

- **Mismatches** (contradictions; alignment-blocking codes set `aligned: false` and prevent opt-in business-context reordering):
  - `period_dates_mismatch`: GSC and GA4 `previous` or `current` dates differ.
  - `period_length_mismatch`: `previous` and `current` durations differ within GSC or GA4.
  - `period_overlap_or_order`: `previous.end >= current.start` within GSC or GA4.
  - `timezone_mismatch`: known timezones disagree across periods or between GSC and GA4.
  - `hostname_mismatch`: known hostnames disagree across GSC, backlog, and GA4, or a source mixes hostnames.
  - `channel_mismatch`: GA4 `channel` is present and not `"Organic Search"`.
  - `currency_mismatch`: known revenue currencies differ (suppresses revenue deltas and revenue tie-breaking; does not block event-based tie-breaking).
- **Warnings** (incomplete or unspecified metadata; do not silently assume alignment):
  - `timezone_unknown`, `hostname_unknown`, `channel_unknown`, `currency_unknown` (revenue without currency on both periods), `coverage_unknown`, `coverage_incomplete` (`capped`, `thresholded`, `other_row_loss`, `sampled`, `skipped_paths`), and `period_gap` (non-contiguous windows).

`coverage` accepts `"unknown"`, `null`, or the dict returned by `gsc_ops.fetch_analytics()` (`capped`, `thresholded`, `other`, `timezone`), and `sampled` for GSC.

## Conversion Changes and Flags

Each task keeps the `gsc_opportunities.backlog()` keys (`page`, `priority`, `signals`, `verify`, `action`) and adds `value`:

- `value.gsc`: `previous_clicks`, `current_clicks`, `clicks_change`, `lost_clicks`, `previous_impressions`, `current_impressions`, `previous_ctr`, `current_ctr`.
- `value.ga4`: `matched`, sessions and change/pct, key events and change/pct, `events_per_session` and change / `events_per_session_change_pp` (percentage points) / pct, plus optional revenue and `revenue_per_session` metrics.
- `value.traffic_up_events_down`: `true` when GA4 periods are self-aligned, `key_events` decreased, and either `sessions` increased or (when GSC and GA4 are aligned) GSC `clicks` increased. `value.traffic_up_events_down_sources` lists `"gsc_clicks"` and/or `"ga4_sessions"`. Returns `null` when required changes are unknown or GA4 periods are misaligned. When `true`, a `traffic_up_events_down` signal is appended to the task's `signals`.

## Ordering

- **Default (`order: "default"` or omitted):** Preserves supplied `backlog` order unchanged. When `backlog` is omitted, sorts by GSC `priority` ascending (`null` last), `lost_clicks` descending (`null` last), then `page` ascending.
- **Opt-in (`order: "business_context"`):** When `aligned` is `true`, sorts by:
  1. `lost_clicks` descending (`null` last)
  2. `previous_key_events` descending (`null` last) — equal losses rank higher pre-loss events first
  3. `current_key_events` descending (`null` last)
  4. `previous_revenue` descending (`null` last) — only when revenue is present with a single aligned currency across both periods
  5. `page` ascending

When `aligned` is `false`, `business_context` ordering is skipped (`ranking.applied: false`, `ranking.reason: "alignment_mismatch"`) and the original order is preserved.

## Limitations

- Page-level join only; this module never attributes GA4 key events or revenue to individual search queries.
- GA4 landing page metrics reflect sessions starting on a URL and cannot isolate post-click UX, pricing, tracking changes, seasonality, or attribution lag.
- Revenue comparisons require uniform currency across both periods; currency conversion is not performed.
- No files are read or written; callers must supply already-aggregated local exports.
- Missing GSC rows on a capped export are not treated as zero clicks (`lost_clicks: null`).

### Opt in for MCP backlog and health reports

Set `SERPWEFT_VALUE` to a private absolute JSON path with `site` (exact allowed property), `order` (optional `business_context`) and the `ga4` pair above. Use unfiltered final Search Console windows. Include Organic Search channel and explicit coverage flags capped, thresholded and other set to false, plus timezone America/Los_Angeles in each coverage object. Supply only equivalent traffic scopes. Google organic clicks and all-engine organic sessions have different denominators. Incomplete or mismatched data keeps the original task order. Only the preselected task list is reranked. No live GA4 credentials are used by the server.
