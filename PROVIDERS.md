# Optional provider requests

Run `serpweft-ops provider request.json` with:

```json
{"provider":"semrush","target":"https://example.org/","database":"us","estimated_cents":20,"budget_cents":30}
```

Illustrative estimates only. Check current plan prices, quotas, data permissions and your provider-side spending cap. Values are your conservative USD cent estimates per invocation. They do not cap an invoice. The preview requires no key. Inspect its scope, then set `execute` to true in the input and pass the exact digest via `SERPWEFT_APPROVE` **only to that process**. The digest binds parameters, is reusable if retained and is not authentication. Set `SERPWEFT_<PROVIDER>_KEY` in the same process with uppercase provider name. Never expose secrets to PR code or MCP. No redirects, automatic retries or secondary calls. Keep JSON responses private.

| Provider | Operation |
|---|---|
| [ahrefs](https://docs.ahrefs.com/en/api/reference/site-explorer) | Domain rating, supply `as_of` YYYY-MM-DD |
| [semrush](https://developer.semrush.com/api/v3/seo/domain-reports/) | Up to ten organic keywords, two-letter database |
| [seranking](https://seranking.com/api/data/backlinks/) | Host backlink summary |
| [dataforseo](https://docs.dataforseo.com/v3/dataforseo_labs/google/domain_rank_overview/live/) | Domain overview, base64 login:password, location_code 2840 and language en by default |
| [pagespeed](https://developers.google.com/speed/docs/insights/v5/reference/pagespeedapi/runpagespeed) | Public page Lighthouse report, device mobile or desktop |
| [crux](https://developer.chrome.com/docs/crux/guides/crux-api) | URL field record for the same device choices |

Use a site root for the first four. Results contain timestamps and scope. Map authorized rows to the competition contract before comparison. Performance accepts saved Lighthouse and CrUX records. Provider tests simulate responses. No paid account is required by the core tools.
