# Offline Portfolio Aggregation

`serpweft-ops portfolio portfolio.json` validates and aggregates in-memory, single-tenant SerpWeft reports with revision trends, policy checks, quality gates, explicit provider costs, and provenance summaries. The command runs strictly offline using the Python 3.11+ standard library: it makes no network requests, reads no credentials, and executes no external providers.

## Scope and isolation

- One call processes exactly one `(site, client)` pair. Every report and every incoming provider handoff must carry identical `site` and `client` values; mismatches raise `ValueError` (CLI exit `2`) instead of merging or dropping cross-tenant data.
- `site` accepts an exact `sc-domain:example.org` property or an `http(s)` URL without wildcards, whitespace, userinfo, query strings, or fragments. `client` accepts lowercase slugs (`[a-z0-9][a-z0-9._-]{0,63}`).
- Unknown keys, non-printable characters, secret-like key names (such as `api_key`, `token`, `secret`, `password`, `authorization`, `cookie`, `credential`), secret-like string values, and fetch URLs in provenance `source` are rejected.

## Input example with alerts, review, and provider handoffs

Combine outputs from `serpweft-ops alerts` and `serpweft-ops review` (or `evidence()`) alongside explicit nonnegative costs for incoming `ahrefs`, `semrush`, or `dataforseo` entries in `export` or `mcp_handoff` mode.

```json
{
  "schema": "serpweft.portfolio.v1",
  "site": "sc-domain:example.org",
  "client": "acme",
  "as_of": "2026-01-30",
  "budget": { "currency": "USD", "limit": 50.0 },
  "policy": {
    "max_blocking": 0,
    "allow_traffic_drop": false,
    "require_review_commit": true,
    "require_digest": false,
    "allowed_providers": ["ahrefs", "semrush", "dataforseo"],
    "max_staleness_days": 7,
    "min_revisions": 2
  },
  "reports": [
    {
      "id": "week-1",
      "site": "sc-domain:example.org",
      "client": "acme",
      "through": "2026-01-22",
      "commit": "1111111111111111111111111111111111111111",
      "alerts": { "through": "2026-01-22", "alerts": [], "baseline": 100, "clicks": 105 },
      "review": { "blocking": 0, "commit": "1111111111111111111111111111111111111111", "profile": "balanced" },
      "provenance": { "source": "serpweft-ops", "exported_at": "2026-01-23", "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" },
      "providers": [
        {
          "provider": "ahrefs",
          "mode": "export",
          "site": "sc-domain:example.org",
          "client": "acme",
          "cost": 10.1,
          "currency": "USD",
          "provenance": { "source": "ahrefs_export", "exported_at": "2026-01-22", "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
        },
        {
          "provider": "semrush",
          "mode": "mcp_handoff",
          "site": "sc-domain:example.org",
          "client": "acme",
          "cost": 5.2,
          "currency": "USD",
          "provenance": { "source": "semrush_mcp", "exported_at": "2026-01-22", "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
        }
      ]
    },
    {
      "id": "week-2",
      "site": "sc-domain:example.org",
      "client": "acme",
      "through": "2026-01-29",
      "commit": "2222222222222222222222222222222222222222",
      "alerts": { "through": "2026-01-29", "alerts": ["traffic_drop"], "baseline": 100, "clicks": 60 },
      "review": { "blocking": 0, "commit": "2222222222222222222222222222222222222222", "profile": "balanced" },
      "provenance": { "source": "serpweft-ops", "exported_at": "2026-01-29", "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" },
      "providers": [
        {
          "provider": "dataforseo",
          "mode": "mcp_handoff",
          "site": "sc-domain:example.org",
          "client": "acme",
          "cost": 4.7,
          "currency": "USD",
          "provenance": { "source": "dataforseo_mcp", "exported_at": "2026-01-29", "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
        }
      ]
    }
  ]
}
```

Run from a checkout:

```sh
serpweft-ops portfolio portfolio.json
```

Or invoke directly in Python:

```python
from gsc_portfolio import portfolio

result = portfolio(payload)
```

## Quality gates and budget rules

Each report must include at least one of `alerts`, `review`, or non-empty `providers`. Costs are summed with `Decimal` arithmetic per provider (`ahrefs`, `semrush`, `dataforseo`) and require an explicit nonnegative finite number and a currency matching `budget.currency`.

Gates evaluate:

- `blocking_regressions`: latest `review.blocking <= policy.max_blocking`.
- `traffic_alerts`: fails when `traffic_drop` is present in the latest revision unless `allow_traffic_drop` is `true`.
- `history_coverage`: revision count meets `policy.min_revisions`.
- `budget`: total incoming provider cost is `<= budget.limit`.
- `provider_policy`: used providers are listed in `policy.allowed_providers`.
- `review_commit`: fails when `policy.require_review_commit` is `true` and any review lacks a commit SHA.
- `provenance_digests`: warns (or fails when `policy.require_digest` is `true`) if any report or provider lacks a 64-hex `sha256`.
- `alert_review_mismatch`: warns when `blocking_regression` in `alerts` disagrees with `review.blocking > 0`.
- `freshness`: checked when both `as_of` and `policy.max_staleness_days` are supplied; fails if the latest report is older than the limit or dated after `as_of`.

## Output and exit codes

Output conforms to `serpweft.portfolio.v1` with `site`, `client`, `status` (`pass`, `warn`, `fail`), `passed`, effective `policy`, `trend` (chronologically sorted `revisions`, `direction`, click and blocking deltas), `budget` (`limit`, `total_cost`, `remaining`, `utilization`, `within_budget`, `by_provider`, `handoff_counts`, `modes`), `gates`, `policy_violations`, and `provenance` (`mode: "offline_in_memory"`, `network_fetched: false`, `sources`, `digests_present`, `digests_total`, `verified_chain`, `digest_sha256`, `note`).

Consistent with `serpweft-ops alerts`, `cohort`, `routes`, `bulk`, and `analytics`, a valid input exits `0` with JSON on stdout (inspect `status`, `passed`, and `policy_violations` in your scheduler or CI step). Invalid input exits `2`.

## Limitations

- All dates, costs, alerts, review counts, and provenance digests are caller-supplied offline attestations; `digest_sha256` is a canonical comparison key, not a cryptographic signature or third-party proof.
- No provider APIs or MCP servers are contacted. Keep raw exports, private reports, and credentials outside untrusted environments.
- Click trends describe observed revisions only and do not establish causality.
- `portfolio()` validates at most 500 reports per call and 50 provider entries per report.

### Multiple properties

For `serpweft-ops sites FILE` provide `client` and a `properties` array containing 1–50 portfolio inputs as above. Duplicated sites and mismatched clients fail. Currency totals remain separate. Run each client in its own trusted job. Tenant labels alone do not authenticate a caller.
