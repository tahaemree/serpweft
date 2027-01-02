# Optional provider requests

Run `serpweft-ops provider request.json` with:

```json
{"provider":"semrush","target":"https://example.org/","database":"us","estimated_cents":20,"budget_cents":30}
```

Illustrative estimates only. Check current plan prices, quotas, data permissions and your provider-side spending cap. Values are your conservative USD cent estimates per invocation. They do not cap an invoice. The preview requires no key. Inspect its scope, then set `execute` to true in the input and pass the exact digest via `SERPWEFT_APPROVE` **only to that process**. Approvals expire after ten minutes and can be used once per ledger. This is a local confirmation, not authentication. Require a single trusted environment and private persistent ledger for all workers. Set `SERPWEFT_LEDGER` to an absolute SQLite path outside your checkout and working directory. Set `SERPWEFT_DAILY_CENTS` and `SERPWEFT_MONTHLY_CENTS` to integer UTC spending limits. A reservation is committed before transmission and retained on failure. Replacing the ledger resets accounting. Set `SERPWEFT_<PROVIDER>_KEY` in the same process with uppercase provider name. Never expose secrets to PR code or MCP. No redirects, automatic retries or secondary calls. Keep JSON responses private.

| Provider | Operation |
|---|---|
| [ahrefs](https://docs.ahrefs.com/en/api/reference/site-explorer) | Domain rating, supply `as_of` YYYY-MM-DD |
| [semrush](https://developer.semrush.com/api/v3/seo/domain-reports/) | 10 organic keywords by default, row_limit up to 1000, two-letter database |
| [seranking](https://seranking.com/api/data/backlinks/) | Host backlink summary |
| [dataforseo](https://docs.dataforseo.com/v3/dataforseo_labs/google/domain_rank_overview/live/) | Domain overview, base64 login:password, location_code 2840 and language en by default |
| [pagespeed](https://developers.google.com/speed/docs/insights/v5/reference/pagespeedapi/runpagespeed) | Public page Lighthouse report, device mobile or desktop |
| [crux](https://developer.chrome.com/docs/crux/guides/crux-api) | URL field record for the same device choices |

Use a site root for the first four. Results contain timestamps and scope. Map authorized rows to the competition contract before comparison. Performance accepts saved Lighthouse and CrUX records. Provider tests simulate responses. No paid account is required by the core tools.

## Offline import

Run `serpweft-ops normalize saved-response.json` on a private SerpWeft provider response containing the endpoint, provider, target, fetched_at and result. The same observations are attached to new responses. A provider-specific metric retains its unit and request scope. An unmapped shape yields no metrics. Confirm field names against your subscription before relying on imported data. Only a supplied DataForSEO cost is reported as USD. Keep reservations separate from actual invoices. No credential is needed for offline normalization.

## Offline quality gate

Run `serpweft-ops provider-check examples/provider-check.json` with saved response envelopes. Set a timezone-aware evaluation instant and freshness limit in hours. Any future, stale, duplicate normalized observation, invalid envelope or unmapped payload blocks the batch (exit 1). Compare the digest only within the same normalizer version. This checks mapped fields. It cannot attest authenticity or detect every upstream schema change. Cost is per row where reported, missing cost is unknown. No API calls. Keep inputs and fingerprints private.

## Scheduled AI visibility

Use `examples/geo-track.json` as a fictional four-source template. Maintain a private rolling file from authorized exports. Append each completed day to dates and append observations with stable prompt IDs, topics and the exact model. Replace the file atomically. Run `serpweft-ops geo-track /private/panel.json` in your daily scheduler after ingestion. Archive stdout privately even on exit 1, which signals missing slots. Keep planned slots even when collection fails. Compare adjacent dates on matched prompts only. Rates use the same denominator for up to five competitors. Switching models requires a new panel. No scraping or inferred answers.

### Measurement validity

Specify the target host or clean HTTPS target for each envelope. Scores must be in [0,100], fractions in [0,1], ranks positive integers and counts whole. Invalid values reject the response. Use disjoint attribution domains because each domain includes its subdomains.

### Daily ingestion

`serpweft-ops geo-track examples/geo-track.json --append examples/geo-day.json --output next.json` merges a daily export into a new private panel. Repeat --append for multiple days. Conflicts stop the import. Exact repeats are idempotent. Calendar gaps between observations are materialized. Schedule `serpweft-ops geo-track next.json` separately for the coverage gate. Keep an explicit expected end date when collection fails entirely. Maintain up to 366 days, 500 scheduled identities and 500,000 panel slots including rivals. Daily sentiment is a supplied brand annotation. Unknown stays unknown. Sum cost_microusd only for priced samples.

### Provider matrix

Run `serpweft-ops provider-matrix examples/provider-matrix.json` on trusted authorized envelopes. Rows stay separate by provider, target, market, device, metric, keyword and URL. Ambiguous timestamps or non-increasing reporting dates suppress deltas. Domain ratings and aggregate traffic cannot supply missing search ranks. Price each request once via checks, never per metric. For user budgets set SERPWEFT_USER_DAILY_CENTS and a host-controlled SERPWEFT_BUDGET_USER on every worker sharing the ledger. Existing global ceilings still apply. Reservations limit approved estimates, not provider invoices.

Import saved rank rows only with explicit matching response.device and report.device. Generic domain reports without device evidence remain available for unsegmented provider analysis. Daily GEO coverage is observed prompts divided by planned prompts. Prompt rate uses observed prompts, mention share uses tracked mentions.

## Market history

Run `serpweft-ops market-history examples/market-history.json`. Replace synthetic rows with authorized, comparable snapshots and keep the keyword universe fixed. Do not mix providers, locales or devices. Maximum 366 snapshot dates. Budgets apply to the full import. The best observed rank per domain and keyword wins. Positive change means an improvement between the latest two supplied dates. Missing rows do not imply a loss. Compare gap counts only for matching collection scopes. Inspect warnings and cost_incomplete. This command never calls a provider.

### Backlink counts

Use `provider` or `provider-batch` with `ahrefs_backlinks` (ISO `as_of` required) or `dataforseo_backlinks` and a clean HTTPS root. Estimate the charge in cents before requesting approval. These use the existing Ahrefs and DataForSEO credentials. Keep host, observation date and provider separate. The [Ahrefs contract](https://docs.ahrefs.com/en/api/reference/site-explorer/get-backlinks-stats) supplies live counts. The [DataForSEO summary](https://docs.dataforseo.com/v3/backlinks/summary/live/) must name the requested host. Missing counts do not mean zero.
