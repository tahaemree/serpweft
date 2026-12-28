# Generative AI Visibility Report (`serpweft-ops visibility`)

`gsc_visibility.visibility(data)` generates a pure, offline, guarded report from user-supplied Google Search Console (`overall` and `generativeAi` scopes) aggregates plus optional independent observations. It never contacts Google, never infers distinct AI surfaces or citations, and never fabricates a composite visibility score.

## Usage

```bash
serpweft-ops visibility visibility-input.json
```

Or call directly from Python 3.11+ (stdlib only):

```python
import json
from pathlib import Path
from gsc_visibility import visibility

report = visibility(json.loads(Path("visibility-input.json").read_text(encoding="utf-8-sig")))
```

## Input Format

```json
{
  "site_url": "https://example.com/",
  "settled_through": "2026-07-01",
  "as_of": "2026-07-01",
  "stale_after_days": 180,
  "periods": {
    "previous": {
      "overall": {
        "start": "2026-05-18",
        "end": "2026-06-14",
        "search_type": "web",
        "data_state": "final",
        "aggregation": "byProperty",
        "filters": {"countries": ["usa"], "devices": ["MOBILE"]},
        "dimensions": [],
        "clicks": 1000,
        "impressions": 20000,
        "capped": false
      },
      "generativeAi": {
        "start": "2026-05-18",
        "end": "2026-06-14",
        "search_type": "web",
        "data_state": "final",
        "aggregation": "byProperty",
        "filters": {"countries": ["usa"], "devices": ["MOBILE"]},
        "dimensions": [],
        "clicks": 120,
        "impressions": 4000,
        "capped": false
      }
    },
    "current": {
      "overall": { "...": "same schema" },
      "generativeAi": { "...": "same schema" }
    }
  },
  "citations": [
    {
      "source": "perplexity",
      "observed_on": "2026-07-01",
      "prompt_count": 20,
      "cited_count": 6,
      "url": "https://example.com/guide"
    }
  ],
  "referrals": [
    {
      "source": "chatgpt.com",
      "start": "2026-06-15",
      "end": "2026-07-01",
      "visits": 85,
      "key_events": 4,
      "period": "current"
    }
  ],
  "content": [
    {
      "url": "https://example.com/guide",
      "last_modified": "2026-01-10",
      "word_count": 240,
      "has_author": true,
      "has_primary_sources": false,
      "has_structured_data": true,
      "has_answer_summary": false
    }
  ]
}
```

## Guardrails and Compatibility Checks

Invalid structures (malformed dates, negative or boolean counts, duplicate referral windows, unsupported `generativeAi` search types/dimensions/filters, or `cited_count > prompt_count`) raise `ValueError`.

Analytical mismatches return `status: "guarded"` with derived `traditional`, `ai_share`, and/or trend deltas set to `null` alongside explicit `guards` and `caveats`:

- **Period alignment**: `overall` and `generativeAi` must share exact `start` and `end` dates inside each period.
- **Compatible denominators**: Both scopes must match on `site_url`, `search_type`, `data_state`, `aggregation`, canonicalized `filters`, and `dimensions` (emitting `<field>_mismatch`, e.g. `filters_mismatch`), with neither marked `capped` (`capped_scope`) or missing metrics (`missing_metrics`), and `generativeAi` clicks/impressions must not exceed `overall` (`ai_exceeds_overall`).
- **Traditional vs AI trends**: When `periods.previous` is supplied, `overall`, `generativeAi`, and `traditional` (`overall - generativeAi` arithmetic residual) trends are guarded against missing periods, caps, `pre_ai_data_start`, mismatched scopes, and unequal settlement. Unequal period lengths emit `unequal_period_lengths` and include `per_day_clicks` / `per_day_impressions` rates.
- **Freshness and settlement**: With `data_state: "all"` and `settled_through`, windows ending after `settled_through` are flagged `unsettled_days`. Comparing settled and unsettled periods blocks trend deltas (`unequal_settlement`).
- **Missing and capped caveats**: Missing scopes or metrics are never treated as zero. `capped: true` suppresses shares, residuals, and trends. Page aggregation (`byPage` or `page` dimension) adds `page_aggregation_counts_per_page`.

## Google Search Console Limitations

These match the constraints documented in `gsc_server.py`:

- **AI data starts `2026-05-18`**: Days before `2026-05-18` have no generative AI data and cannot be treated as zero; AI shares, residuals, and trends touching earlier dates are blocked with `pre_ai_data_start`.
- **Supported search types**: `generativeAi` supports only `web`, `webMultimodal`, and `discover`.
- **Supported dimensions and filters**: `generativeAi` supports only `page`, `country`, `device`, and `date` (no `query`, `searchAppearance`, `brandedClassification`, or `hour`).
- **No average position or queries**: Any supplied `position` on `generativeAi` is ignored (`ai_position_ignored`) and reported as `null`.
- **No distinct AI surface breakdown**: Google aggregates AI Overviews and AI Mode inside `generativeAi` (and Discover AI features under `discover`). This report always returns `limitations.distinct_ai_surfaces: "unavailable"`.
- **No inferred citations or visibility score**: `limitations.visibility_score` is always `null`, and `limitations.citations_inferred_from_gsc` is always `false`.

## Independent Observations and Content Hints

- **`citations`**: Optional sample-based, user-provided prompt observations tagged `derived_from_gsc: false`. Summarized per source without claiming population-wide coverage.
- **`referrals`**: Optional analytics referral visits by AI source, tagged `derived_from_gsc: false`. Duplicate `(source, start, end, period)` entries raise `ValueError`. Excludes dark/stripped referrers and unclicked mentions; never merged with GSC clicks.
- **`content`**: Optional editorial hygiene hints (`stale_content`, `missing_freshness_date`, `future_freshness_date`, `thin_content_hint`, `missing_author_attribution`, `missing_primary_sources`, `missing_structured_data`, `missing_answer_summary`) evaluated deterministically against `as_of` (or `settled_through`, or current period `end`). Only explicit `false` flags trigger missing-attribute hints. They do not predict or guarantee AI inclusion or citations.

## Paired answer observations

Use `serpweft-ops geo examples/geo.json` with authorized answer observations from any provider, including ChatGPT or Gemini. Supply stable, pseudonymous prompt IDs, consistent topics, actual source, model version, locale, device and calendar dates. Enter explicit mention labels and cited links, including empty lists for observed absences. Never enter full conversations. Missing prompts are excluded from both denominators. Citations and brand mentions are counted once per matched answer. External-only domains can include neutral references. Review these before treating them as competitors. This descriptive panel stays independent of AI referral traffic and GSC impressions.

### Citation history

Run `serpweft-ops geo-history examples/geo-history.json`. Supply 2–366 scheduled ISO dates and append authorized observations from each run. Label sources explicitly, for example ChatGPT, Google AI Mode, Gemini or Perplexity. Retain model, locale, device and stable prompt IDs. The expected count assumes each series observed at least once was scheduled every date. Entirely unobserved prompts cannot be inferred. Inspect matched counts and gaps before comparing mention and citation rates. Changed models form new series. Lost pages are measured only among matched prompts. This import never scrapes engines or calls paid APIs.
