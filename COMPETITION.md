# Competitive analysis (offline exports)

`serpweft-ops competition input.json` analyzes optional, authorized third-party exports locally via `gsc_competition.competition(data)`. It uses only the Python 3.11+ standard library, performs no network requests, and never fetches untrusted URLs.

Keep third-party exports private and outside public logs. Each export must set `"authorized": true` and include provenance fields (`provider`, `source`, `as_of`, `locale`, `device`). Passing no `exports` (or `[]`) returns `status: "no_exports"` with empty findings.

## Supported providers and field mapping

| Normalized field | `dataforseo` | `ahrefs` | `semrush` |
|---|---|---|---|
| Keyword | `keyword_data.keyword`, `keyword` | `Keyword`, `keyword` | `Keyword`, `keyword` |
| Position | `ranked_serp_element.serp_item.rank_absolute`, `rank_absolute`, `rank_group`, `position` | `Current position`, `Position` | `Position` |
| Previous position | `...rank_changes.previous_rank_absolute`, `previous_rank_absolute`, `prev_rank`, `previous_position` | `Previous position` | `Previous Position` |
| Volume | `keyword_data.keyword_info.search_volume`, `search_volume` | `Volume`, `Search volume` | `Search Volume`, `Volume` |
| Difficulty | `keyword_data.keyword_properties.keyword_difficulty`, `keyword_difficulty`, `kd` | `KD`, `Difficulty` | `Keyword Difficulty`, `KD` |
| Intent | `keyword_data.search_intent_info.main_intent`, `main_intent`, `intent` | `Intent`, or boolean flags (`Informational`, `Commercial`, `Transactional`, `Navigational`) | `Intent` (`I`, `C`, `T`, `N`, or full labels) |
| URL / Domain | `...serp_item.url`, `url` / `...serp_item.domain`, `domain`, `target` | `Current URL`, `URL` / `Target`, `Domain` | `URL` / `Domain`, `Competitor` |
| SERP features | `...serp_item_types`, `serp_item_types`, `serp_features` | `SERP features` | `SERP Features` |
| Backlink ref / target | `domain_from`, `referring_domain` / `domain_to`, `target_domain` | `Referring domain`, `Domain` / `Target`, `Target domain` | `Domain`, `Source domain`, `Referring domain` / `Target` |
| Authority / Follow | `domain_from_rank`, `rank` / `dofollow`, `is_dofollow` | `Domain rating`, `DR` / `Type` (`dofollow`/`nofollow`) | `Authority Score`, `AS` / `Nofollow` (inverted) |

## Concrete input example

```json
{
  "own_domain": "example.com",
  "as_of": "2026-12-25",
  "competitors": ["rival1.com", "rival2.com"],
  "budget": {
    "max_cost_usd": 25.0,
    "max_credits": 5000,
    "max_rows": 5000,
    "max_findings": 20,
    "max_age_days": 30
  },
  "exports": [
    {
      "provider": "dataforseo",
      "source": "d4s-serp-us-desktop",
      "as_of": "2026-12-20",
      "locale": "en-US",
      "device": "desktop",
      "authorized": true,
      "cost_usd": 1.25,
      "credits": 50,
      "keywords": [
        {
          "keyword_data": {
            "keyword": "cloud backup pricing",
            "keyword_info": {"search_volume": 2400},
            "keyword_properties": {"keyword_difficulty": 35},
            "search_intent_info": {"main_intent": "commercial"}
          },
          "ranked_serp_element": {
            "serp_item_types": ["featured_snippet", "people_also_ask"],
            "serp_item": {
              "rank_absolute": 2,
              "domain": "rival1.com",
              "url": "https://rival1.com/pricing"
            }
          }
        }
      ],
      "backlinks": [
        {"domain_from": "shared.org", "domain_to": "example.com", "domain_from_rank": 60, "dofollow": true}
      ]
    },
    {
      "provider": "ahrefs",
      "source": "ahrefs-organic-us",
      "as_of": "2026-12-20",
      "locale": "en-US",
      "device": "desktop",
      "authorized": true,
      "cost_usd": 0.0,
      "credits": 120,
      "keywords": [
        {
          "Keyword": "backup checklist",
          "Current position": 14,
          "Previous position": 4,
          "Volume": 1200,
          "KD": 22,
          "Current URL": "https://example.com/checklist",
          "Target": "example.com",
          "Informational": true
        }
      ],
      "backlinks": [
        {"Referring domain": "gapblog.io", "Target": "rival1.com", "Domain rating": 72, "Type": "dofollow"}
      ]
    },
    {
      "provider": "semrush",
      "source": "semrush-gap-us",
      "as_of": "2026-12-21",
      "locale": "en-US",
      "device": "desktop",
      "authorized": true,
      "cost_usd": 0.0,
      "credits": 40,
      "keywords": [
        {"Keyword": "enterprise backup", "Position": 2, "Search Volume": 900, "Intent": "T", "Domain": "rival2.com"}
      ],
      "backlinks": [
        {"Domain": "gapblog.io", "Target": "rival2.com", "Authority Score": 78, "Nofollow": false}
      ]
    }
  ]
}
```

## Output and findings

The JSON report includes `status` (`reported`, `no_exports`, or `budget_exceeded`), `provenance`, `budget`, `warnings`, `summary`, `intent_summary`, `serp_features`, `backlink_overlap` (`overlap`, `gap`, `own_only`), and bounded `findings`.

Findings are deterministically sorted by priority (0–100, heuristic) and capped at `budget.max_findings` (default `20`, hard cap `100`):

- `lost_keyword`: own domain dropped from a previous top-20 ranking (out of top 100, off page 1 `<= 10` to `> 10`, or down `>= 5` positions), or was marked `lost`.
- `content_gap`: competitor ranks in top 20 and own domain has no observed ranking.
- `keyword_gap`: competitor ranks in top 20 and leads own domain by `>= 3` positions.
- `backlink_gap`: active referring domain links to competitor(s) and not to `own_domain`.

## Provenance, safety, and budget controls

- Every export must declare `authorized: true`, a known `provider`, non-empty `source`, ISO `as_of`, `locale`, and `device` (`desktop`, `mobile`, `tablet`, `all`).
- Warnings flag `mixed_providers`, `mixed_locale`, `mixed_device`, `date_spread` (>7 days), `stale_export` (older than `max_age_days`, default 30 when root `as_of` is given), `cost_unreported`, `skipped_rows`, `skipped_urls`, and `deduplicated_rows`.
- Over-budget totals (`max_cost_usd` default `50.0`, `max_credits` default `10000`, `max_rows` default `5000`, hard cap `20000`) return `status: "budget_exceeded"` with empty `findings` instead of processing silently.
- URLs are validated strictly with `urllib.parse.urlsplit`; only `http`/`https` without credentials are accepted, query strings and fragments are stripped, and unsafe values (e.g. `javascript:`, `file:`) are skipped and counted.

## Limitations

- Third-party rank, volume, difficulty, intent, and authority metrics are vendor estimates, not Google Search Console ground truth or causal predictions.
- Comparing exports across different providers, locales, devices, or dates introduces bias; review `warnings` before acting.
- Cost and credit fields reflect caller-reported accounting; this offline comparison never calls a provider.
- Priority scores are deterministic triage heuristics, not traffic or revenue forecasts.
- Outbound anchor text and link placement quality are not evaluated; verify referring domains manually before outreach.
- Backlink authority fields (`domain_from_rank`, `DR`, `AS`) are validated on a `0–100` scale; normalize vendor scores that use a wider scale (such as DataForSEO's `0–1000` rank) before import.

## Saved provider bridge

Use `reports` in the competition input alongside own_domain. Each entry requires authorized=true, device (verified from the originating report) and response (saved SerpWeft Semrush response). Optional cost_usd records reported cost. Use the same UTC fetch date, provider, device and market. Querying the domain report supports row_limit 1–1000, default 10. Preview and approve each exact plan, including the estimated cost for every row. Unknown keyword volume stays null in findings. Continue using authorized backlink exports for referring-domain gaps. [Semrush field reference](https://developer.semrush.com/api/v3/seo/domain-reports/).

### Crawl and ranking reconciliation

Convert authorized spreadsheet or MCP exports into arrays of rows as shown in `examples/reconcile.json`. Preserve the original column names. Run `serpweft-ops reconcile examples/reconcile.json`. Include a Screaming Frog crawl and one or both ranking providers. Use the same collection day, country, device and exact hostname. Exclude queries and fragments explicitly. Missing rows stay unknown. Disagreement is reported per query without averaging positions. A ranking URL marked non-indexable requires manual inspection. No new account or live API call is required.
