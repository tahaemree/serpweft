# Lab and field performance review

`gsc_performance.performance(data)` compares saved Lighthouse reports (lab) and optional Chrome UX Report API responses (field) per URL and form factor without network access. Invoke it via `serpweft-ops performance input.json` from your installed package.

## Input format

Supply UTF-8 JSON with up to 500 unique `(url, form_factor)` entries. Each side (`base` and `current`) accepts a raw Lighthouse JSON report object or a list of repeated runs, plus an optional CrUX `records:queryRecord` response (or its Google API `error` envelope) and optional `field_samples` count.

```json
{
  "commit": "abcdef1",
  "mode": "strict",
  "min_lab_runs": 3,
  "min_field_samples": 100,
  "budgets": {
    "default": {
      "lab": {"score_min": 90, "lcp_ms": 2500, "cls": 0.1, "tbt_ms": 200},
      "field": {"lcp_ms": 2500, "cls": 0.1, "inp_ms": 200}
    },
    "article": {
      "lab": {"score_min": 85, "lcp_ms": 2800}
    }
  },
  "thresholds": {
    "lab": {"score_drop": 5, "lcp_ms": 250, "cls": 0.05, "tbt_ms": 50},
    "field": {"lcp_ms": 250, "cls": 0.05, "inp_ms": 50}
  },
  "entries": [
    {
      "url": "https://example.org/blog/post",
      "form_factor": "mobile",
      "template": "article",
      "base": {
        "lighthouse": [/* raw LHR objects */],
        "crux": {/* optional raw CrUX response */}
      },
      "current": {
        "lighthouse": [/* raw LHR objects */],
        "crux": {/* optional raw CrUX response */}
      }
    }
  ]
}
```

Templates inherit from `budgets.default`, which inherits from the built-in defaults above. Set any budget metric to `null` to disable that check. Form factors accept `mobile`/`PHONE`, `desktop`/`DESKTOP`, and `tablet`/`TABLET`.

## Metrics and lab/field separation

- **Lab (Lighthouse)**: `score` (0–100, converted from LHR `categories.performance.score` 0–1), `lcp_ms` (`largest-contentful-paint`), `cls` (`cumulative-layout-shift`), and `tbt_ms` (`total-blocking-time`). Repeated runs report the median of valid runs per metric.
- **Field (CrUX)**: `lcp_ms` (`largest_contentful_paint.percentiles.p75`), `cls` (`cumulative_layout_shift.percentiles.p75`, parsed from string or number), and `inp_ms` (`interaction_to_next_paint.percentiles.p75`).
- Lab TBT is never substituted for field INP, and field values are never merged into lab scores.

## Regression gate and exit status

- **Budget checks** evaluate `current` values against the entry template budget.
- **Regression checks** compare `current` against `base` using `thresholds` (drop for `score`, increase for latency and CLS metrics).
- **Lab errors**: runs with `runtimeError` (other than `NO_ERROR`) or missing `categories`/`audits` are excluded from the median. Partial errors add a caveat; zero valid current runs add a `lab_all_failed` finding.
- **Modes**: `strict` (default) sets `blocking` and `gate.exit_code = 1` when any budget, regression, or error finding is present. `advisory` sets `blocking = 0` and `gate.exit_code = 0` while reporting `gate.would_block` and all findings.
- `require_lab: true` treats a missing `current.lighthouse` input as a blocking error in strict mode. Missing optional CrUX data adds a caveat and never blocks the gate.

## Caveats and limitations

- Absent, malformed, or errored metrics remain `null` and are never fabricated.
- Runs below `min_lab_runs` (default 3) record `*_lab_low_runs`; optional `field_samples` below `min_field_samples` (default 100) record `*_field_low_sample`.
- The CrUX API does not publish raw sample counts and returns `404` / `NOT_FOUND` for low-traffic URLs or origins; these become `*_crux_not_found` caveats.
- Origin-level CrUX fallbacks (`record.key.origin` without `url`) record `*_field_origin_fallback`. Deltas are skipped with `field_scope_mismatch` when `base` and `current` field scopes differ.
- URL and form-factor mismatches between the entry and imported Lighthouse or CrUX records are surfaced as caveats.
- Single-run lab tests fluctuate significantly due to CPU, network, and cache noise; repeat runs in a controlled environment.
