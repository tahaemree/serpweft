![SerpWeft](https://raw.githubusercontent.com/tahaemree/serpweft/v18.0.0/assets/banner.png)

[Türkçe](README.tr.md) · [GitHub Release](https://github.com/tahaemree/serpweft/releases/tag/v18.0.0) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [Roadmap](ROADMAP.md)

[Try the 60-second review](https://tahaemree.github.io/serpweft/) · [Get started with v18](V18.md) · [Explore the sample dashboard](https://tahaemree.github.io/serpweft/sample.html) · [Configure an editor](#editor-setup)

Run `serpweft analyze . --public dist --base https://example.org --output ../audit.html` in a project with built HTML. No login is needed. [Agent workflow and migration](V18.md) · [Validation limits](V18.md#validation)

[Build and verify](WORKFLOW.md) · [Monitoring](MONITOR.md) · [Controlled studies](MEASURE.md)

**SerpWeft** helps Codex and Claude Code investigate search traffic changes, trace them to the right source files and verify a build before release. The MCP reads allowlisted Search Console properties and optional host-provided evidence. Your editor controls code changes.

## Review a release in one command

From an installed checkout run `serpweft-ops release examples/dashboard.json --output private-review`. This fictional example intentionally exits **1** after writing a blocked review. Run `serpweft-ops verify-release private-review` before opening `private-review/report.html`. Exit 0 from verification only verifies integrity.

[Release guide](RELEASE_GUIDE.md) · [Dashboard](DASHBOARD.md) · [Providers](PROVIDERS.md) · [Pilot results](PILOT.md)

## From diagnosis to a measured release

Try `python -S scripts/shop_demo.py` from a checkout. The synthetic 100-page catalog loses three internal links and accidentally adds noindex to a product. It accounts for 30% of the matched clicks. The repaired build has no new findings. No Google account is needed.

1. In Codex or Claude Code, start with `seo_health_report` and `preview_seo_change`. Review scope, prior declines, CTR uncertainty and rollback. The editor applies only authorized changes.
2. Rebuild and compare both snapshots locally or with [SerpWeft SEO Review on Marketplace](https://github.com/marketplace/actions/serpweft-seo-review). Start in advisory mode. Use private traffic weights only in a trusted environment.
3. After deployment, record the real publication date and commit. Read the [deployment guide](DEPLOYMENTS.md) for a complete example. The server stays read-only. Snapshot creation is explicit.
4. Check `track_seo_experiment` for saved 7, 14 and 28 day milestones, overlapping releases and comparisons against the rest of the site. A change in traffic alone cannot establish cause.

Upgrading from 3.x requires no history migration. Existing records remain readable. The analytics examples pin `GSC_DATA_STATE=final` for stable comparisons. The default is `all`. See [current behavior](#reliable-metadata-comparisons) for display limits, optional caching and the new build checks.

## Quick start

With [uv](https://docs.astral.sh/uv/) installed, run the released wheel directly. This checks local configuration without connecting to Google. A missing profile and property list are expected on the first run.

```sh
uvx --from https://github.com/tahaemree/serpweft/releases/download/v18.0.0/serpweft-18.0.0-py3-none-any.whl serpweft doctor
```

[Connect Google](#start-on-windows) · [Agent setup](#use-with-a-coding-agent) · [Sample output](examples/site-report.json)

> Investigate the mobile traffic drop under /guides/. Show which queries account for the change. Before touching a shared template, identify affected routes and a rollback plan. Compare both builds.

![SerpWeft offline example](https://raw.githubusercontent.com/tahaemree/serpweft/v18.0.0/assets/review.png)

## Five steps from data to a verified change

1. `list_properties()` confirms the exact project ID. For setup trouble call `doctor(live=true)`.
2. `seo_health_report(site_url="sc-domain:example.com", limit=5)` compares two complete 28-day totals and uses three page windows and two query/page windows to prepare tasks. This is seven analytics reads plus the freshness lookup. Optional `inspect_top` checks up to three URLs. Skip this broad report when the target page is already known.
3. Select a task only after reviewing its evidence. Use its `next_call` for `plan_page_fix`. Optional `include_devices`, `include_inspection` and `deep` add detail at extra quota cost. Low coverage, missing totals and unmatched rows require further checks.
4. Run `audit_page_html` on sanitized rendered public markup. The host agent maps routes to source, makes authorized edits and rebuilds. Compare with `serpweft-verify` and rerun project tests before publishing.
5. After real deployment, call `track_seo_experiment` for a registered record, or `measure_page_change` with the publication date. Neither tool publishes or schedules a follow-up.

The server provides 32 read-only tools. HTML checks flag untyped JSON-LD nodes for review. Set `include_metadata=true` to see declared types. This is not rich-result validation. Reports distinguish `missing_totals`, `no_baseline` (no earlier period to compare), `freshness_unknown`, `partial` and `reported`. The last status means the requested signals were returned, not that all pages were observed. An inspection result is independent of the data status. No aggregate score predicts rankings.

Run `uv run --no-sync python scripts/demo.py` after installation for a [fictional report and change preview](examples/site-report.json). It uses the real prioritization logic with fixture data.

## Change preview and migration to 3.0

Trace the route in Codex or Claude Code first. Example arguments for `preview_seo_change` follow. The host owns edits and supplies estimates. The server never opens these paths. Supply sanitized public HTML for render checks. See [release notes](#release-notes) for the PR action and post-deployment snapshots.

Restart clients. Consume the MCP `structuredContent` object instead of parsing legacy strings. Check `status=no_data` and `isError=true`. Period comparisons use `missing_p2/missing_p1` in place of `new/lost`. Existing deployment records remain readable.

```json
{
  "site_url": "sc-domain:example.com",
  "page_url": "https://example.com/tr/blog/",
  "kind": "template",
  "source_files": ["src/blog/layout.tsx"],
  "affected_pages": 12,
  "countries": "tur",
  "detail": "compact"
}
```

## Start on Windows

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git. Enable the [Search Console API](https://console.cloud.google.com/apis/library/searchconsole.googleapis.com) in your own project. Configure consent, add your test user if applicable and download a **Desktop app** OAuth client JSON from [Google Auth Platform](https://console.cloud.google.com/auth/clients). Keep it outside your checkout, in a folder accessible only to your account.

```powershell
git clone --branch v18.0.0 https://github.com/tahaemree/serpweft.git
Set-Location serpweft
uv sync --locked --no-dev --no-editable
.\.venv\Scripts\serpweft.exe login --profile seo --client "C:\Private\client.json"
(Resolve-Path .\.venv\Scripts\serpweft.exe).Path
```

On Linux or macOS use `./.venv/bin/serpweft` and an absolute client path. Login opens a browser from your terminal and waits on 127.0.0.1 for up to three minutes. Check the account and grant only Search Console read access. While the Google consent screen is in Testing, [a login lasts seven days](https://developers.google.com/identity/protocols/oauth2#expiration). Run `login` again when the tools report an expired sign-in. The OS vault stores the client credentials and refresh token. Remove the downloaded JSON from shared or synced folders.

Replace the example executable and properties in the MCP client configuration. Windows accepts forward slashes in JSON. Restart the client.

```json
{
  "mcpServers": {
    "serpweft": {
      "command": "C:/Tools/serpweft/.venv/Scripts/serpweft.exe",
      "env": {
        "GSC_PROFILE": "seo",
        "GSC_ALLOWED_SITES": "sc-domain:example.com,https://example.org/blog/",
        "GSC_DATA_STATE": "final"
      }
    }
  }
}
```

Use a separate profile and MCP process per client. Only one credential source per process. The optional Claude and Cursor plugin templates expect the installed executable on PATH and the same environment configured in the host. For predictable configuration use the absolute executable above.

| Setting | Meaning |
|---|---|
| `GSC_ALLOWED_SITES` | Required comma-separated exact property IDs, case and trailing slash included. An empty list denies access. Wildcards have no special meaning. |
| `GSC_EXPERIMENTS_DIR` | Optional absolute private directory for named publication records. Configure identically in the CLI and MCP host. |
| `GSC_PROFILE` | Named OS vault entry created by login. Use letters, numbers, dash or underscore. |
| `GSC_CREDENTIALS_PATH` | Alternative to a profile. Absolute path to a trusted Google service account key. Give the account restricted access only to approved properties. |
| `GSC_DATA_STATE` | `all` (default) includes recent partial data. `final` requests settled results on tools that support it. |

Call `get_capabilities` offline, then `list_properties` to verify Google access. Missing sites usually indicate an exact-name mismatch or missing Google permissions. For profile replacement, run login again and restart. To remove a local grant, run `serpweft logout --profile seo`, restart all clients and [revoke Google access](https://myaccount.google.com/connections). Old upstream grants and token files require separate cleanup.

## Find the pages worth investigating

Ask your assistant to run `prioritize_pages(site_url="sc-domain:example.com", limit=5)`, explain each loss and compare the top page's queries using the returned dates. The tool uses two adjacent 28-day windows ending on the last verified complete day. If freshness cannot be established, it stops.

Example with illustrative data. A page falls from 100 clicks on 1,000 impressions to 40 on 1,100. At its previous 10% CTR it would have had 110 clicks. The 60-click decline consists of a 70-click CTR loss offset by a 10-click benefit from higher visibility. Check the query mix, position and device breakdown before editing the snippet.

The split uses the previous CTR for changes in impressions and current impressions for changes in CTR. A position decline of at least two places steers the next check towards ranking when CTR dominates. This is a diagnostic heuristic. [Google may return a subset of rows](https://developers.google.com/webmaster-tools/v1/searchanalytics/query). Only matched pages are ranked by lost clicks. The report counts unmatched pages and flags the 25,000-row cap. Results are observations, not causal estimates or a traffic forecast.

| Task | Tools |
|---|---|
| Review and experiments | `doctor`, `seo_health_report`, `generate_seo_backlog`, `track_seo_experiment` |
| Page workflow | `plan_page_fix`, `audit_page_html`, `measure_page_change` |
| Discovery | `find_keyword_cannibalization`, `find_content_decay`, `find_quick_wins`, `find_internal_link_opportunities` |
| Setup and scope | `get_capabilities`, `list_properties`, `get_site_details` |
| Priorities | `prioritize_pages`, `diagnose_traffic_drop`, `compare_search_periods` |
| Search and AI | `get_search_analytics`, `get_advanced_search_analytics`, `get_search_by_page_query`, `get_performance_overview`, `get_ai_performance` |
| Indexing | `inspect_url_enhanced`, `batch_url_inspection`, `check_indexing_issues` |
| Sitemaps | `get_sitemaps`, `list_sitemaps_enhanced`, `get_sitemap_details` |

## Use with a coding agent

Open the target project with a host that can edit its source. The `seo_fix` MCP prompt guides investigation, authorized edits and verification. You can also copy [skills/seo-fix](skills/seo-fix) into the target project's `.agents/skills/seo-fix/` for Codex or `.claude/skills/seo-fix/` for Claude Code. The editor controls writes and deployment. This MCP never modifies source, publishes or changes Google properties.

- `plan_page_fix(site_url, page_url)` compares two settled 28-day windows using exact page filters. Four concurrent requests retrieve query rows and independent totals after freshness lookup. Each window samples up to 500 queries. Only matched queries can appear in the five largest losses. Check click coverage and missing rows.
- `audit_page_html(site_url, page_url, html)` checks up to 500,000 characters of sanitized public HTML offline. It returns issue codes and checks, never the submitted markup. Look at the rendered page and HTTP headers separately. Review [title guidance](https://developers.google.com/search/docs/appearance/title-link), [canonical intent](https://developers.google.com/search/docs/crawling-indexing/consolidate-duplicate-urls) and [index directives](https://developers.google.com/search/docs/crawling-indexing/block-indexing) before changing shared templates.
- `measure_page_change(site_url, page_url, deployed_on, days=28)` compares equal 7, 14 or 28 day windows around an actual deployment date (YYYY-MM-DD). The deployment day is excluded. Incomplete dates return `pending`. Absent dates return `missing_before`, `missing_after` or `missing_data`. CTR change uses percentage points and lower position is better. No causal inference.

For static builds use `.venv/bin/serpweft-verify --base https://example.com/ --before old --after new` (Windows uses `.venv\Scripts\serpweft-verify.exe`). This offline command checks UTF-8 HTML in both public build directories, including new title, description and H1 collisions and removed files. `duplicates` lists every collision in the new build. It maps `blog/index.html` to `/blog/` and preserves other file extensions. Use rendered snapshots for dynamic routes. Exit 0 means no new warnings, 1 means review differences, 2 means invalid input. Review deliberate removals and redirects manually.

When upgrading from 1.x, check out the new tag and run `uv sync --locked --no-dev --no-editable --reinstall-package serpweft` before restarting the client.

## Verify and update

```sh
uv sync --locked --no-editable
uv run --no-sync python -m unittest -q
uv run --no-sync python scripts/e2e_check.py
uv run --no-sync python scripts/audit_lock.py
```

The first two checks use fixtures and an unconfigured stdio subprocess. The audit sends only locked package names and versions to OSV. For an optional live check set the documented environment variables and run `uv run --no-sync python scripts/live_check.py`. It reads properties and prints only the permitted count.

After reviewing dependency changes, use `uv lock --upgrade`, then `uv export --locked --no-dev --no-emit-project --no-header -o requirements.txt`. Repeat the checks and review both files together. CI runs on pushes, pull requests and weekly. To use Docker mount a restricted service account file read-only at runtime, set the path and allowlist and use interactive stdin without a TTY or exposed port. The optional bundle script requires a trusted local mcpb CLI and a pre-existing vault profile.

## Migration and 18.0.0 options

- Install in a fresh directory and update the executable in your client. Keep one server enabled. Existing OS vault profiles, GSC variables and both legacy commands (`gsc-readonly`, `gsc-verify`) still work. Original upstream token files are never imported.
- For Claude Desktop, install uv, create a vault profile, then open the .mcpb from [Releases](https://github.com/tahaemree/serpweft/releases/tag/v18.0.0). For Docker, run `docker load -i serpweft-docker.tar.gz` and use the command below.
- On advanced analytics, `row_limit` controls the fetch and `return_limit` trims the sorted result. Coverage is measured before trimming. Period comparison accepts 1–1000 results. Net matched query loss informs confidence. On plan_page_fix, `include_ai=true` compares available AI impression shares from May 18, 2026 onward. A 10-point swing prompts review and makes no causal claim. The legacy explained share is gross.
- Preview accepts `history_days` of 7, 14 or 28. Tracking exposes `confounded_by` for concurrent edits. On measurement, `pre_trend=true` requests one extra window. A trend is descriptive.
- Set `GSC_MAX_SESSION_CALLS` to cap API attempts per process. Zero means unlimited. Use `doctor` for counters.
- For CI, `serpweft-verify --format sarif` emits review findings. Optional `--weights weights.json` accepts a private map such as `{"index.html":9,"blog/index.html":1}`. The changed fraction of assigned weight is `at_risk_share`. It does not predict traffic.

```sh
docker run --rm -i --mount type=bind,src=/absolute/private/sa.json,dst=/run/sa.json,readonly -e GSC_CREDENTIALS_PATH=/run/sa.json -e GSC_ALLOWED_SITES=sc-domain:example.com ghcr.io/tahaemree/serpweft:v18.0.0
```

[seo-fix](skills/seo-fix/SKILL.md) · [indexing-audit](skills/indexing-audit/SKILL.md) · [content-opportunities](skills/content-opportunities/SKILL.md) · [cannibalization-check](skills/cannibalization-check/SKILL.md) · [seo-weekly-report](skills/seo-weekly-report/SKILL.md)

## Verification and reporting options

### Reliable metadata comparisons

The offline verifier now compares complete title, description and H1 lists while keeping display previews bounded. Run `python -m unittest test_offline` with stock Python 3.11+. `python scripts/benchmark.py` generates 10,000 small pages and 25,000 synthetic rows locally and reports timing and peak traced Python allocations.

### Internal link graph

Add `--graph candidate.json` to serpweft-verify for complete snapshots only. It checks new broken links and orphans within the selected base, ignoring fragments and queries. Use a fresh private output file. Set `SERPWEFT_GRAPH` to its path and `SERPWEFT_PILLARS` to a JSON array of priority URLs to break backlog ties. See [WordPress export](examples/wordpress/README.md).

### Click-weighted change review

On a trusted machine run `serpweft weights --site sc-domain:example.org --base https://example.org/ --build old --output private.json`. Use matching `--url-style` values. Pass `--weights private.json --max-risk-share 0.2` to serpweft-verify. The share covers changed SEO signals among matched clicks from the last 28 settled days. It does not predict lost clicks. Review unmatched counts and the 100k cap. Google may omit rows. Keep weights out of Git and untrusted jobs.

### Bounded analytics

Advanced and AI grouped reports default to 100 displayed rows. Set `output=tsv` for `rows_tsv` or increase `return_limit` up to 25000. Advanced reports support `max_pages` (1–4), `aggregation_type`, `hour`, `searchAppearance` and `brandedClassification` subject to property and API support. Display truncation is separate from Google pagination. Dates default to Pacific time. Positive `position_delta` means improvement, with period one treated as current. Legacy fields retain their original signs. Set `SERPWEFT_INSPECTION_BUDGET` for a local session cap and optionally `SERPWEFT_CACHE_DB` for final window reuse. Read SECURITY.md before enabling plaintext storage.

### Technical SEO checks

The verifier checks reciprocal hreflang within the build, language tags on HTML documents, skipped heading levels and long title or description heuristics (70/170 characters). `--sitemap` supports a flat index with up to 1,000 sibling XML files directly below the base URL, 50 MiB and 50,000 entries combined. No network fetches. `--format sarif` includes rule IDs, severity, page locations and fingerprints. Page-level locations use line 1.

## Release notes

[18.0.0 · SerpWeft](RELEASE.md)

### Earlier improvements

seo_health_report returns no_baseline for a property without an earlier period and still lists tasks. Comparisons stay null. Queries at positions >10 to 20 with 10 or more impressions become near_first_page candidates (low confidence under 100), so small sites get a starting point. Sites without recent impressions use the last settled day with data from the past 90 days. serpweft-verify also flags new duplicate descriptions and H1 headings. Its duplicates field lists existing ones without failing the check. login names the exact file or consent problem, an expired login says which command to run, and doctor reports a missing login offline.

### 3.0.0

Use preview_seo_change for a pre-edit review. It runs plan_page_fix with device evidence, checks optional HTML and looks for previous declines among the ten latest same-kind records. The host supplies source labels and estimated route count. Missing inputs stay unknown. Use detail=detailed for full evidence. The MCP never edits or publishes.

### 2.5.0

Use a private GSC_EXPERIMENTS_DIR. Append `--kind title --issue ctr` to record. After settlement run `serpweft snapshot --id seo-01 --site sc-domain:example.com --days 28` to store click delta and CTR uncertainty once per window. seo_history filters by page_url and kind offline. Review previous declines before repeating a change. No automatic learning or attribution.

### 2.4.0

In a pull_request job after producing two public builds, use the offline action below with Python 3.11+ and Bash. Pin a reviewed commit for production. CLI equivalents --sitemap and --max-affected are optional. Supply one matching UTF-8 urlset, no indexes or remote fetch. Impact counts changed SEO findings and metadata summaries, not every HTML change. Exit 1 requires review, 2 means invalid input.

[SerpWeft SEO Review](https://github.com/tahaemree/serpweft-action) also provides JSON, SARIF, a job summary and advisory mode. The original embedded Action remains available.

```yaml
- uses: tahaemree/serpweft@v18.0.0
  with:
    base: https://example.org/
    before: build-main
    after: build-pr
    sitemap: build-pr/sitemap.xml
    max-affected: '25'
```


### 2.3.0

MCP successes now return structured objects including no_data. Python functions retain legacy strings where applicable. Unmatched period metrics are null (missing_p1 or missing_p2). Try seo_health_report with page_prefix=https://example.com/tr/, countries=tur, devices=MOBILE and detail=compact or detailed. Scope also applies to generate_seo_backlog and prioritize_pages. doctor shows process counters (API attempts, window hits, tool calls), not billing.

### 2.2.0

Quick wins compare peer medians. plan_page_fix(include_devices=true) separates traffic mix and within-device CTR. Gross matched losses divided by net loss can exceed 1 when gains offset losses. Health coverage compares visible clicks to property totals, which may aggregate differently. measure_page_change adds the rest-of-site estimate, missing sides, query coverage and an approximate two-proportion test. Repeated impressions, seasonality and concurrent changes prevent causal claims.

### 2.1.0

The server reuses up to 12 settled report windows for 10 minutes in memory. Restart after account changes. Quota cooldown is shared, expired access is refreshed once on 401, and date lookup errors retain safe diagnostics. Docker includes both CLI commands. CI runs for main and PRs.

### 2.0.1

Review noindex removal and lost schema types in serpweft-verify. Missing tags and duplicate tags are distinct. Inspection failures are unknown. Confirmed click losses rank first. Updated indexing, weekly and content skills.

### 2.0.0

Start with seo_health_report for settled site metrics and prioritized tasks with explicit next calls. Optional inspect_top verifies up to three pages. plan_page_fix supports include_devices. diagnose_traffic_drop supports deep=true. Advanced analytics reuses first-page totals on subsequent pages.

### 1.5.0

generate_seo_backlog groups five settled queries into a single list per property. Priorities are observed losses, unconfirmed disappearances, query overlap, then illustrative CTR gaps. Use a separate private absolute GSC_EXPERIMENTS_DIR per project in both terminal and host. Set GSC_ALLOWED_SITES in the terminal, then run `serpweft record --id seo-01 --site sc-domain:example.com --page https://example.com/a/ --deployed-on 2026-06-01` only after publication. Call track_seo_experiment with site_url and experiment_id. Records contain the ID, property, public URL, date and category labels. Delete the JSON and corresponding .result files to forget a deployment.

### 1.4.0

Use find_keyword_cannibalization for overlap and leader changes (20 impressions per competing URL), find_quick_wins for CTR gaps at positions 3–5, >5–10, >10–15 and >15–20 (100 impressions and three peers), find_content_decay for consecutive losses over three complete 28-day windows, and find_internal_link_opportunities with page_url and newline-separated existing_sources. These are candidates, not automatic edits. Each window is capped at 25,000 returned rows.

### 1.3.0

Run `serpweft doctor` or `doctor(live=true)` for a redacted diagnostic. Review dropped_candidates separately. plan_page_fix supports deep=true (25,000 vs 500 queries) and include_inspection. Low confidence means missing, thin (<50% click coverage), capped, non-declining or unverified index evidence. Higher confidence still requires source verification. measure_page_change compares site growth by default, with optional query_deltas. HTML metadata is opt-in. serpweft-verify accepts --url-style strip-html or directory and repeatable --exclude globs.

### 1.2.0

Matched-only loss ranking, both periods of coverage, calendar gap checks and final-date truncation. Concurrent freshness calls share one request. Failed lookups cool down for 30 seconds. Reads use six slots and at most two transient retries. Batches preserve order and inspect each unique URL once.


## Credits

SerpWeft is an independent community project derived from [Amin Foroutan’s mcp-gsc 0.6.0](https://github.com/AminForou/mcp-gsc/tree/c14acf58e8e6cf7b825995ede92f95533864e50c). Thanks to the original author and contributors. The [original MIT notice](LICENSE) is preserved. This project is unaffiliated with Google.

### Accurate URL and query comparisons

Normalize UTF-8 link paths without decoding reserved separators. Detect new broken targets even if counts are unchanged. Validate query combinations before Google access. Period comparison reports row coverage and accepts optional `include_totals` for click coverage (up to two extra calls).

### Review policies and reachable pages

Use `--profile balanced` to warn on length and heading hints. The default strict profile blocks every regression. `--policy policy.json` supports rules and dated exceptions. `--graph` now checks reachability from the home page when present. See [policy examples](POLICY.md).

### Offline deployment evidence

Add `--deployment evidence.json`, `--redirects _redirects`, `--headers _headers` and `--sitemap-coverage` for a complete export. New global robots blocks, invalid product fields, broken moves and rendered indexing mismatches are flagged. See [artifact formats](POLICY.md).

### Traffic exposure and source evidence

Use `weights --coverage` to include the final date, cap and unmatched clicks. Pass that private file to `serpweft-verify --weights FILE`. `changed_share` keeps the old risk gate. `regressed_share` counts each active error page once among matched clicks, `regressed_returned_share` includes unmatched clicks in its denominator. Neither predicts lost traffic. Optional `--sources FILE` maps build paths to repository paths for SARIF. Line numbers refer to generated HTML only.

### Paired deployment measurements

Run `serpweft-ops cohort study.json` for paired click differences. See [measurement guide](MEASURE.md) for inputs, assumptions and inconclusive states. Deployment records now fingerprint headings, resolved canonicals, robots and schema types. Single-click noise no longer flags prior declines.

### Route manifests and Action parity

Use `serpweft-ops routes routes.json` with the [route guide](ROUTES.md). Configure `SERPWEFT_ROUTES` with its output for preview evidence. The bundled and standalone Action v2 share the review implementation. CI compares their JSON and SARIF output.

### Organic landing page outcomes

Use `serpweft-ops analytics ga.json` for local GA4 aggregates or `analytics-live` with a separate read-only service account. See [analytics setup](ANALYTICS.md). Set `SERPWEFT_ANALYTICS` to the saved report to add landing page context in preview. No GSC credentials or query-level attribution are used.

### Streaming Search Console exports

Run `serpweft-ops bulk bulk.json` against a [BigQuery CSV export](BULK.md) or set `weights --coverage --requests 4` to budget page reads. Both paths feed the same verifier.

### Scheduled milestones and traffic alerts

Schedule `serpweft monitor --site SITE --id ID` daily on a trusted host. Run `serpweft-ops alerts daily.json` to flag traffic drops and blocking changes. See [monitoring](MONITOR.md) for thresholds and privacy.

### From pull request to measured deployment

Start with the [v5 workflow](WORKFLOW.md). `serpweft-ops review` binds a balanced build check to one exact route and a host-declared commit. Preview the evidence in MCP, record a report digest and link rollbacks. Incomplete redirects retain removal findings. Pair with Action v2.0.1. Existing deployment records and strict verifier commands remain supported.

### Additional link checks from main

Available from a source checkout. Run `python -S scripts/link_review.py --before old --after new --base https://example.org/ --fragments --minimum minimum.json`. Both final options are optional. The default report lists drops in distinct incoming pages for surviving routes. A UTF-8 JSON file such as `{"https://example.org/product.html":2}` requires at least two linking pages. Exit 1 for unmet minimums or newly broken static fragment targets when enabled. Dynamic IDs are outside scope. Use complete builds and keep output private.

### Compare growth and absolute click effects

`serpweft-ops cohort study.json` now defaults to paired growth differences in percentage points. Predeclare `primary_metric` before publication. Both paired intervals and exclusion counts are in the [measurement guide](MEASURE.md). Use `decision` to withhold a recommendation when the result is sensitive to scale.

### Check effective crawl rules and redirect destinations

Inspect [deployment captures](DEPLOYMENT_CHECKS.md) using route-specific Googlebot rules. Repeated robots headers, invalid renders and the final DOM of a redirect now affect the result. Recheck existing exceptions against the new findings.

### Validate route identities and bound agent responses

[Validation guide](VALIDATION.md) covers alternate URLs, Product offer changes, SARIF source paths and `--entrypoint` for builds with multiple roots. Set `data_state="final"` on `compare_search_periods` for settled comparisons. A null advanced row limit now returns at most 100 rows.

### Review pull requests with a working demo

Run `python -S scripts/pr_demo.py` for a complete offline break-and-repair example. [Action v2.2.0](https://github.com/tahaemree/serpweft-action/releases/tag/v2.2.0) groups blockers, warnings, evidence and next steps. [Setup](PR_GUIDE.md) includes optional source details. Keep private reports out of public logs.

### Capture JavaScript changes on local builds

[Optional browser capture](CAPTURE.md) compares the first response and rendered DOM in mobile or desktop Chromium. Run `serpweft-capture --help` to collect local screenshots, redirect evidence and diagnostic counts or import saved artifacts. Playwright remains opt-in.

### Prioritize organic landing pages by value

Run `serpweft-ops value report.json` to compare landing page changes in sessions, events and optional revenue. The [value guide](VALUE.md) covers opt-in ranking, period checks, incomplete coverage and the host-only `SERPWEFT_VALUE` setting.

### Freeze study designs before deployment

Use `serpweft-study --help` to register matched pages, a primary metric and a dated horizon in a private store. [Study guide](STUDIES.md) includes placebo windows, sensitivity, rollback links and power guidance. Relative effects in studies are fractions. Cohort output uses percentage points.

### Review portfolio trends and provider budgets

Use `serpweft-ops portfolio FILE` for one property or `serpweft-ops sites FILE` for a compact list of properties belonging to one client. [Portfolio guide](PORTFOLIO.md) covers revisions, alerts, declared provider costs, provenance and policy violations. These reports never initiate paid requests.

### Identify shared layouts before editing a page

`serpweft-ops frameworks project.json` combines tracked files, explicit manifests and optional bounded snippets across seven frameworks. [Mapping guide](FRAMEWORKS.md) describes candidate confidence and shared layouts. Load the result via `SERPWEFT_ROUTES` to surface sibling checks in preview.

### Separate lab performance from field experience

Use `serpweft-ops performance input.json` to [compare Lighthouse and CrUX exports](PERFORMANCE.md). Apply per-template budgets and review median runs. Strict mode returns exit 1 on blockers. Advisory mode records what would block.

### Compare authorized competitor exports offline

`serpweft-ops competition input.json` finds lost rankings, keyword, intent, content and backlink opportunities from [mapped Ahrefs, Semrush and DataForSEO exports](COMPETITION.md). Verify locale, freshness and declared spend before acting. No third-party requests run.

### Compare generative search visibility without inferring citations

`serpweft-ops visibility input.json` checks scope alignment before comparing Search Console aggregates. [Visibility guide](VISIBILITY.md) separates observed citations, AI referrals, search impressions and editorial freshness. No composite score or inferred split between surfaces.

## Editor setup

```sh
uv tool install https://github.com/tahaemree/serpweft/releases/download/v18.0.0/serpweft-18.0.0-py3-none-any.whl
serpweft login --client /private/desktop-oauth.json --profile seo
serpweft setup --client codex --profile seo --site sc-domain:example.org
```

Replace the example path and property. Choose `codex` for TOML or `claude` / `cursor` for JSON. Merge the printed snippet into the client configuration, preserving existing servers. The client must find `serpweft` on PATH. Restart it and call `doctor`. Setup writes no client files. Only login opens the browser and uses the OS vault.

[Browser evidence](CAPTURE.md) · [Business outcomes](VALUE.md) · [Studies](STUDIES.md) · [Portfolio](PORTFOLIO.md) · [Templates](FRAMEWORKS.md) · [Performance](PERFORMANCE.md) · [Competitors](COMPETITION.md) · [AI observations](VISIBILITY.md)

### Revision-bound SEO workspaces and guided setup

Combine review evidence, traffic, performance, business outcomes and prior experiments in a scoped offline plan. Run `serpweft-ops workspace examples/workspace.json` from a checkout, or opt in via `preview_seo_change`. Use `serpweft setup` to generate editor settings. Existing configurations continue to work. No automatic deployment or paid lookups. [Workspace guide](https://github.com/tahaemree/serpweft/blob/v18.0.0/WORKSPACE.md) · [Interactive demo](https://tahaemree.github.io/serpweft/).

### Keep risk and evidence consistent across previews

Reject invalid severity and observation counts. Workspace reports retain unmapped findings. Set required_evidence to a list of routes, traffic, business, performance or experiments to block incomplete reviews. preview_seo_change now propagates high risk and accepts include_ai.

### Detect redirect and indexing conflicts

Check meta refresh, expired unavailable_after dates, canonical and alternate HTTP Link fields and blocked noindex routes. Dates without zones use UTC. Delayed refresh and ambiguous expiry dates are advisory in balanced mode.

### Compare source and rendered SEO signals

Run serpweft-verify with --deployment and --device mobile or desktop. Count losses in titles, H1, internal destinations, language alternates and product markup. Review link and heading losses as warnings in balanced mode.

### Estimate changed template exposure before merging

Supply changed_files to workspace with a trusted route manifest. The private change_impact summary deduplicates affected URLs and separates historical matched clicks from unknown coverage. PR summaries give verification and rollback guidance without disclosing traffic counts.

### Monitor published pages at two checkpoints

Run serpweft-ops watch on approved HTTPS pages at 15 minutes and 24 hours. Includes a scheduler helper, explicit request ceiling and incident deduplication. See MONITOR.md.

[Request formats and cost controls](PROVIDERS.md)

### Preview costs and approve one provider request

serpweft-ops provider prepares a dry-run digest for six fixed provider endpoints. A matching host approval, credentials and an explicit cost ceiling are required before one request. No automatic billing or retries. See PROVIDERS.md.

### Reuse verified page parses between builds

Use --parse-cache /private/site.json outside both snapshots. Reuse is keyed by parser revision, normalized URL and content digest. Site-wide checks still run. See VALIDATION.md for cold and warm parity measurements.

### Map internal authority and find content gaps

serpweft-ops network measures click depth, poorly linked pages and query overlap. Graph export distinguishes nofollow hints and counts parameterized links without disclosing query values. Sitemap coverage excludes blocked and ambiguous routes.

### Learn from comparable deployments without hiding uncertainty

serpweft-ops lessons and preview_seo_change summarize saved changes on the same host, first path segment and change type. Separate overlaps, rollbacks and missing outcomes before reporting the median observed click change. No causal inference.

[Offline dashboard guide](DASHBOARD.md)

### Inspect private reports in an offline dashboard

Run serpweft-ops dashboard examples/dashboard.json --output report.html. Search tasks, review blockers and navigation, inspect traffic, rankings, AI observations and release history. No web service or CDN. See DASHBOARD.md.

### Measure pilot accuracy and replay public pull requests

Replay 36 archived HTML pairs across three public repositories. The verifier caught 72 controlled mutations. Natural pairs produced no regression signals, so real-world precision remains unknown. Use serpweft-ops pilot for separately labelled deployments. See PILOT.md.

### SerpWeft 7 · From code changes to verified release evidence

Create a private review with `serpweft-ops release examples/dashboard.json --output private-review`. The blocked example returns 1 by design. Inspect report.html and run `serpweft-ops verify-release private-review`. Includes the agent input, file hashes, affected routes, verification and rollback guidance. No automatic publishing. [Release guide](https://github.com/tahaemree/serpweft/blob/v18.0.0/RELEASE_GUIDE.md) · [Pilot limits](https://github.com/tahaemree/serpweft/blob/v18.0.0/PILOT.md) · [Interactive dashboard](https://tahaemree.github.io/serpweft/sample.html).

### Require evidence for the reviewed page

The release gate now checks route totals and focus-page coverage. Zero clicks count as measured. Empty, unknown or unrelated observations cannot satisfy required_evidence.

### Keep incompatible analytics out of prioritization

Only score key events when site, organic channel, complete coverage, dates and declared time zones match. Unmatched observations remain visible with explicit gaps. See WORKSPACE.md.

### Align live and offline indexing checks

Live checks now evaluate HTTP canonical and language links alongside HTML. Scoped expiration dates accept RFC commas and trailing directives. Body metadata gets separate diagnostics.

### Preserve pagination without exporting arbitrary query strings

Link comparisons retain numeric page and bounded language tags. Set SERPWEFT_QUERY_KEYS=category,color only for public slug values. Graph variants remain separate from file reachability. Changing policy invalidates cached parses.

### Retry failed watch observations independently

Watch accepts checkpoints in minutes per release or page from 5, 15, 60, 1440, 10080, 20160 and 40320. Defaults remain 15 and 1440. Two retries at +5 and +15 minutes cover network failures, 429 and 5xx. Persist previous state. Unknown responses never resolve an incident. Start a fresh state file when upgrading.

### Reserve provider budgets before sending requests

Provider previews issue a single-use approval for ten minutes. Execution requires an external SQLite ledger plus daily and monthly estimate caps. See [provider setup](PROVIDERS.md).

### Measure pilot uncertainty and expand the public replay

[Pilot guide](PILOT.md) adds Wilson intervals, follow-up coverage and a readiness gate. Archived HTML from 125 PRs across seven repositories caught all 250 seeded cases with zero stable-control alerts. No human precision claim.

### Plan scoped edits and rollback from route evidence

Declare proposed change types by source in workspace change_types. CLI and MCP previews show verification requirements, representative routes and explicit rollback scope. See [workspace](WORKSPACE.md).

### Compare late DOM changes and viewport captures

Use --settle-ms 500 and --screenshot-dir with loopback capture. Diagnostics include late DOM changes, open shadow counts and hydration hints. [Capture guide](DEPLOYMENT_CHECKS.md) includes a private visual comparison.

### Suggest comparable control pages before registration

Run serpweft-ops match examples/match.json before registering an experiment. Match four aligned weeks within device, country and brand segments. Review exclusions and power before proceeding.

### Normalize provider observations with provenance

Provider results include a versioned observations envelope, explicit scope and optional reported cost. Reprocess saved outputs offline with serpweft-ops normalize FILE. Missing metrics remain unknown. See [providers](PROVIDERS.md).

### Review source changes and monitoring in one private report

The dashboard shows before and after values, source lines, scope, watch status, reserved cents and reported USD. Optional operations rows must match the client, property and revision. Windows screenshot capture uses software rendering.

### SerpWeft 8 · Reproducible agent handoff

Create private release bundles with an ordered agent handoff, verified dashboard inputs, source-specific simulations and explicit review gates. Verification rebuilds the outputs. Use the producing version to verify legacy bundles. [Upgrade and workflow](RELEASE_GUIDE.md) · [Interactive demo](https://tahaemree.github.io/serpweft/).

### Upgrade the MCP runtime and repair live header checks

MCP SDK 2.4.1, uv 0.14.0 and the Python 3.15 container replace the old runtime. Reinstall the locked environment. HTTP Link alternatives and canonical aliases now share normalized page identity. A failed fetch never clears a previous content incident.

### Respect release decisions and verify bundle provenance

Agent tasks carry explicit decisions, impact, unmapped findings and permitted next actions. Set SERPWEFT_MANIFEST_SHA256 from a trusted independent source for pinned verification. Regenerate bundles with the same producer version.

### Maximize valid experiment matches before minimizing distance

Control selection now optimizes pair count first and pre-period distance second. Exhaustive comparisons with an independent oracle cover all 512 three-by-three eligibility graphs.

### Index shared routes and reuse unchanged local parses

Workspace plans precompute source counts and sibling membership. For trusted local iterations only, pair --parse-cache with --trust-file-stats to skip rereading unchanged files. Always run a content-verified pass for release decisions.

### Detect weak anchors and incomplete JavaScript renders

Inspect generic link text, JavaScript-only navigation, empty app roots, blocked scripts and styles, rendered noindex and canonical destination status. These signals warrant review in context.

### Flag topic drift without blocking deliberate rewrites

The offline comparison adds non-blocking content_advice for lexical drift, intent changes, heading and title divergence, lost copy and competing titles. The evidence is heuristic. No text is sent to an external model.

### Schedule traffic-ranked watch batches and retain alert history

Generate watch batches with serpweft-ops watch-plan from a local sitemap. Track bounded same-host redirects, keep incident history and opt in to count-only notifications. See [monitoring](MONITOR.md).

### Connect authorized rank reports to competition analysis

Import saved Semrush reports into competition without credentials. Organic previews now bind row count and selected fields. See [comparison inputs](COMPETITION.md). CI pins Action 2.4.0.

### Measure AI citations and brand mentions on matched prompts

Run serpweft-ops geo examples/geo.json on authorized, independently collected observations. Compare like-for-like prompts and review competitor-only topics, cited pages, brand rates and missing observations. No generated or inferred citations.

### Evaluate controlled conversion and revenue outcomes

Use serpweft-ops outcomes examples/outcomes.json to compare registered page pairs. The report checks study scope, tests pre-period differences and shows bootstrap intervals for key events and revenue. See [measurement](MEASURE.md).

### Use comparable outcomes in source-specific agent plans

For each proposed edit review related tests of the same kind on currently mapped routes. Overlapping, uncertain and reversed changes are excluded. Prior declines require an explicit review. Suggestions never authorize publishing.

### Prioritize multiple projects in a private dashboard

Use serpweft-ops dashboard examples/portfolio-dashboard.json --output portfolio.html to switch between projects, filter by risk and sort evidence. Portfolio reports include every selected client. Keep them internal.

### SerpWeft 9 · From source review to measured outcomes

The CLI, release bundle and read-only MCP preview now share approval decisions, source history, lexical advisories and follow-up checkpoints. Recompute optional GEO, rank and study evidence offline. [Migration and quick start](V9.md) · [Private portfolio](WORKSPACE.md) · [Validation](PILOT.md).

### Distinguish access screens from index regressions

Watch retries suspected interstitials as unobserved. Use required_text only as documented in MONITOR.md.

### Detect implicit head closure before canonical links

Canonical checks now account for body elements and text inside an explicit head. A noscript fallback that can close the head in a script-disabled parser produces a separate review signal. Compare browser results before editing.

### Review large HTML without sending it through MCP

Run serpweft-ops page-summary with a private JSON file containing page_url and path. Send only the returned summary to audit_page_html as html encoded page-summary:SHA256:JSON with the trusted summary_sha256. See WORKSPACE.md.

### Compare source, parsed and rendered pages across devices

Run serpweft-ops devices with a trusted loopback origin, commit and paths. Four isolated captures compare desktop and mobile with scripting off and on. Missing observations return exit 1. See CAPTURE.md.

### Resume large local SEO inventories in bounded batches

Run serpweft-ops inventory on an immutable HTML build. A private SQLite checkpoint stores compact evidence per URL. Resume until complete and verify the build separately before release. See WORKSPACE.md.

### Bind repair plans to device evidence and signed manifests

Workspace tasks separate generated lines from declared source locations. Require devices for focus and affected pages. Optionally verify a detached Ed25519 signature from trusted CI. See RELEASE_GUIDE.md.

### Join crawl exports with authorized ranking evidence

Run serpweft-ops reconcile examples/reconcile.json. Pair Screaming Frog Internal HTML rows with saved Semrush and Ahrefs exports. Review unmatched URLs, technical conflicts and provider disagreements independently.

### Review multilingual intent, coverage and competing pages

Run serpweft-ops content-map examples/content-map.json. Inspect Turkish topic gaps, protected names, equivalent terms, overlapping targets and missing links before an edit. These are advisory signals.

### Follow AI citations across observation dates

Run serpweft-ops geo-history examples/geo-history.json. Inspect gained and lost sources for identical prompts and explicit missing observations across the requested schedule.

### Connect recurring incidents to deployments

Monitor HTML alternates and schema types, compare sitemap snapshots and rank incidents by clicks. Run serpweft-ops incident-history on ordered watch reports to group recurring alerts by private URL fingerprint and commit.

### Account for shared templates in revenue estimates

Optional predeclared clusters in outcomes give each independent group equal weight. Intervals require complete observations and at least five independent units. See MEASURE.md.

### Inspect repair evidence and pilot readiness

Use serpweft-ops doctor for offline setup diagnostics and the Repairs tab to inspect line mappings, shared sources and device coverage. Pilot reports now separate human-reviewed field evidence from the historical sample threshold.

### SerpWeft 10 · Verify the change before release

Use the [v10 guide](https://github.com/tahaemree/serpweft/blob/v18.0.0/V10.md) to migrate to release/4 and agent/3, review source locations, verify CI identity and compare device evidence. Explore the [interactive example](https://tahaemree.github.io/serpweft/sample.html) with fictional ranking, language and citation history.

### Verify inventory content and resume by URL

Inventory now rehashes build content on every invocation and fills missing URL rows. A changed build requires a new state file.

### Separate multilingual access screens from articles

Watch recognizes common challenge titles in five languages and retains genuine article checks. See MONITOR.md.

### Freeze experiment groups and verify CI provenance

Register clusters inside the study. Pre-trend screening now includes exactly ten percentage points. Strict CI can require both a commit and independent evidence.

### Compare language, link targets and late DOM changes

Devices now samples the rendered DOM twice by default. Inspect late fields and cross-device differences separately. Unmeasured or changing results require review.

### Crawl authorized public pages within explicit limits

Use serpweft-ops crawl on an approved HTTPS host. Budget includes robots and redirects. Review the link graph, canonical groups and unvisited sitemap entries. See MONITOR.md.

### Prioritize shared sources in pull request reviews

PR summaries highlight shared regressions and missing mappings without publishing paths. Private review bundles include before and after counts, device coverage and rollback guidance.

### Verify scoped agent repairs against a common baseline

Use serpweft-ops repair-check on two workspace snapshots and a trusted source allowlist. Approval remains manual. See the seo-fix skill.

### Match Turkish forms against declared query terms

Content maps now expose term coverage, common Turkish case and possessive forms, multilingual intent words and protected names. Keep editorial review for ambiguous words.

### Check provider freshness and mapping before analysis

Run `serpweft-ops provider-check examples/provider-check.json` for an offline quality gate across saved provider responses. See PROVIDERS.md.

### Track scheduled AI citation panels

Run `serpweft-ops geo-track examples/geo-track.json` to compare matched citation and mention rates and flag missed collection dates, including never-observed prompts.

### Distinguish bulk rollouts from repeated evidence

Inspect the Lessons tab for deployment windows, positive windows and distinct commits. Source recommendations now require repeated evidence and retain the decline veto.

### Start an offline review in one command

Run `serpweft init` in a private parent folder. Open `serpweft-demo/index.html`, try `serpweft audit serpweft-demo/workspace.json` or `serpweft dashboard serpweft-demo/dashboard.json --output review.html`. `connect` prints setup for your client. Bare `serpweft` continues serving MCP over stdio.

### Verify each repaired page before handoff

Start with `serpweft init`. Run `serpweft repair-check examples/repair-check.json` from the checkout. The v11 gate requires stable scope, mapped edited sources and device evidence for resolved findings. See [the migration guide](https://github.com/tahaemree/serpweft/blob/v18.0.0/V11.md).

### Unify HTTP evidence and follow the observed redirect graph

Crawl now interprets robots and Link headers like watch. Redirect loops and links ending at 404 or 410 are resolved across already queued URLs.

### Keep URL and severity in repair evidence

Repair checks now distinguish moved, duplicated and escalated findings. See WORKSPACE.md for the expanded identity fields. MCP project data rejects ambiguous JSON.

### Reject invalid provider metrics and overlapping attribution

Missing target scopes and out-of-range values fail provider checks. GEO tracking rejects overlapping rival domains to avoid counting a citation twice.

### Merge daily AI observations without losing missing days

Use geo-track with --append and --output to merge daily exports. The monthly fixture covers 3,000 observations, measured cost and supplied sentiment.

### Review exact Git snapshots in one command

scripts/pr_check.py compares clean archived revisions, collects the diff, and writes private evidence plus a bounded PR summary. Draft creation is optional and revision checked. See WORKFLOW.md.

### Inspect mobile links and international routes

Capture open shadow links with a bound on size, use a mobile user agent, check language and region codes and flag relative hreflang targets.

### Keep provider history and per-user spending separate

Compare authorized provider snapshots using provider-matrix. Rich keyword dimensions survive normalization. User budgets share the global reservation transaction.

### Resume scheduled monitoring and deduplicate incidents

The pulse command persists scheduling and events in SQLite. Conditional requests reuse ETags. Host backoff respects Retry-After. See MONITOR.md for scheduler setup.

### Compare business outcomes on registered cohorts

Add independent CRM and Search Console aggregates to outcomes. Value reports accept aligned AI referral context without crediting conversions to a prompt. See MEASURE.md.

### Verify every repaired file against the Git diff

Use serpweft handoff to verify Git ancestry, enforce host-authorized paths and prepare a private release candidate. Inspect the Evidence tab for gaps and rollback steps. See [the v12 workflow](https://github.com/tahaemree/serpweft/blob/v18.0.0/V12.md).

### Verify every shared route beyond the task preview

Repair checks use all mapped pages, even with max_pages=1. Supply devices.pages or devices.batches with matching commit and unique paths. Missing siblings stop review.

### Isolate monitoring retries

Pulse stores URL retries separately for transport failures, unexpected 304 and unsupported content. Prior incidents and ETags survive. Host policy, rate limits and 5xx still pause the host.

### Validate observation dates and temper outcome estimates

Domain metrics share one HTTPS root identity. Use ISO dates and supply data_state=final and overlap=false on GSC outcomes. Family intervals use Bonferroni across outcomes. Constant differences warrant caution even with a narrow bootstrap interval.

### Guard mobile rendering and seal repair evidence

Use verify on the handoff root. Store its seal independently as SERPWEFT_HANDOFF_SHA256 to detect replacement. Pin the candidate manifest separately for strict CI. PR checks reject filtered archive paths and misplaced flags after --trusted-build. Script changes to robots and canonical require investigation.

### Analyze a local build in one command

Run `serpweft analyze . --base https://example.org` on static output. Override detection with `--public dist`. Optional `--traffic clicks.json` takes `{"/":[20,5]}` from comparable finalized GSC windows. No build scripts run. Use a clean export for dynamic apps. Robots rules are checked per page, sitemap presence alone does not prove coverage.

### Prepare source-scoped agent reviews

Run `serpweft fix --review --public out --allow-source app/page.tsx` from a Next project. Repeat allow-source and pass `--sources routes.json` with `{"/":"app/page.tsx"}` for explicit mapping. Check the hash before edits. Only the host agent can edit. Handoffs distinguish repair_changed_files and cumulative_changed_files.

### Trace canonical and language relationships across pages

Crawl checks observed canonical destinations, reciprocal alternates, inbound counts and duplicate titles. Enable pagination with pagination=true for bounded ?page=N. Resume using frontier URLs as fresh seeds with new robots checks. Export links with gsc_live.edge_csv. Unreached URLs remain candidates, never confirmed orphans.

### Measure daily AI visibility and competitive share

geo-track accepts a one-day baseline. Daily share divides observed brand mentions by all tracked brand mentions within each source, model, locale and device. No mentions yields null. Cost is in micro-USD, unknown costs stay missing. Compare mention_delta_pp on matched prompts only. Identity preserves case-sensitive prompt IDs and distinct hosts.

### Rank five source-level priorities by observed impact

Workspace groups every candidate before preview truncation. Blocking errors rank first, followed by priority score, observed events and clicks. Clicks measure exposure, never projected gains. Review coverage, effort and follow-up checks alongside each source. AI schedules now accept up to 5,000 rows under the same total work limit.

### Keep a private rolling incident digest

Use `serpweft-ops pulse` on a single persistent scheduler. Each tick includes trailing seven-day event counts. Set SERPWEFT_PULSE_NOTIFY=1 and configure SERPWEFT_NOTIFY to opt into count-only delivery. Pending deliveries retry on a later tick. Protect the SQLite file.

### Show priorities and printable client briefs

Open Priorities in dashboard for the five highest-ranked groups. Links now shows all recorded edges. Generate a separate aggregate-only printable brief with `serpweft-ops brief examples/dashboard.json --output brief.html`. Inspect before sharing. No source names, routes or client identifiers appear in that brief.

### Resume bounded crawls and align browser decisions

Set SERPWEFT_CRAWL_DB to a private absolute SQLite path and pass run_id for single-writer continuation after each completed tick. Resume with identical seeds and policy. Use a new ID to refresh. Device blockers now include cross-device differences and critical shared script changes. See V13-VALIDATION.md.

### From local site analysis to a verified repair

Create a searchable offline audit in one step with `serpweft analyze . --public dist --base https://example.org --output ../audit.html`. Trace shared titles and internal paths, prepare source-scoped Codex or Claude Code tasks and verify the full Git handoff before human review. Use authorized daily AI and organic lead aggregates with explicit first-party aliases. See [the v13 guide](V13.md) for strict CI migration and [validation](V13-VALIDATION.md) for measured limits.

### Keep target identity in repair checks

Repair evidence includes target and schema identity. New targets block review even when totals fall. Skipped files stay visible in fix plans. Handoff pins accept either hex case.

### Validate link flags, device scope and AI denominators

Textual nofollow, ugc and sponsored markers no longer count as followed endorsements. Imported rank devices must match provider evidence. Daily panels include missing cohorts, coverage and per-prompt rates.

### Map exported routes consistently

Use --url-style strip-html or directory on analyze and fix. Enable --slash-aliases only on sites with known redirects. Ambiguous Next route groups still require an explicit map.

### Observe late JavaScript before accepting device evidence

Device comparisons now wait 3.75–5 seconds by default and require 750 ms without observed mutations. Explicit settle_ms remains fixed. See CAPTURE.md for limits.

### Schedule bounded crawls across authorized hosts

Use crawl-many with up to four distinct approved hosts. Persistent sessions honor server cooldowns, rotate failing pages and quarantine repeated 5xx responses. Inspect incomplete before relying on coverage.

### Explain link depth, internal weight and similar content

Analyze separates followed links from raw links, lists unconfirmed HTML targets and sitemap discrepancies, and computes a relative internal weight. Similarity samples five-word phrases from up to 4,096 words. Verify candidates manually.

### Prioritize index risk and measured business loss

Pass --traffic examples/impact.json on matching paths. Review possible unintended exclusions first, then event and click losses. Click change separates impression and CTR components when both windows have exposure.

### Track comparable competitor snapshots

Run `serpweft-ops market-history examples/market-history.json` for rank movements, landing-page changes, keyword, content and backlink gap trends with cost provenance. Positive rank changes indicate improvement.

### Monitor daily AI citations and missing observations

Schedule `serpweft-ops geo-track panel.json --inbox exports --through YYYY-MM-DD`. Missing days stay visible. Citation domains are counted once per answer. Partial windows cannot generate comparable alerts. No paid model calls.

### Compare agent repairs against a saved source plan

Save `serpweft fix --review --public out --allow-source app/page.tsx --output ../plan.json`. Rebuild after approved edits and repeat with `--baseline-plan ../plan.json`. A clean comparison still requires browser evidence and Git handoff.

### Explore risk and architecture in one offline report

Use analyze --output for a printable standalone report. Pick a priority or depth to drill into matching routes. Compare coverage, missing targets, traffic components and sitemap discrepancies in the same file.

### Verify crawl capacity and replay controlled regressions

Run `python scripts/benchmark14.py` from a checkout to replay five mutations on 200 synthetic targets and checkpoint 10k and 100k page trees. Network and sleeps are mocked. A full queue now reports truncation only if a new URL was actually omitted. Older full checkpoints remain conservative.

### SerpWeft 14 · Review every changed source

[Start with an interactive audit](https://tahaemree.github.io/serpweft/audit.html) or [follow the migration guide](https://github.com/tahaemree/serpweft/blob/v18.0.0/V14.md). Track impact, architecture, competitor history and citation coverage. Regenerate baselines. A comparison now requires a cleared finding for each changed source. Routes linked only via a retained query variant are marked separately. Publishing stays manual.

### Trace failed redirects and report uncertain canonicals

Crawl now reports links entering a loop and labels missing or inaccessible canonical targets canonical_target_unverified. A robots exclusion cannot prove non-indexability. Checkpointed scans quarantine HTTP 429 after three attempts and retain host cooldowns. Followed URLs get priority at the 2,000-link cap.

### Match nested routes and normalize comparison inputs

Nested Next.js route groups now resolve together. Rank history normalizes hosts, breaks ties deterministically and exposes the observation interval. AI imports treat mentions as a set and reject substantive conflicts.

### Verify URL-only repairs against both source maps

URL-only regression evidence can clear only when the same owner appears in both route maps, is changed within scope and has current device evidence. Missing or conflicting sources still block.

### Wait for application readiness before ending DOM checks

Default device captures now take a second sample at five seconds. Trusted previews can set data-serpweft-ready="true" on html after hydration to finish earlier after a quiet interval. A pending signal blocks verification.

### Join crawl evidence with mobile and desktop DOM changes

Run `serpweft-ops render-review examples/render-review.json`. Supply crawl output and authorized HTML and DOM pairs for each observed URL. Duplicates and mismatched HTML hashes are rejected. Missing coverage or sensitive differences exit 1. No external JavaScript runs. Keep captures private.

### Simulate internal links and compare route depth

Run `serpweft-ops simulate-links examples/simulate-links.json` with a fresh fix plan and add/remove edge pairs. Comparisons now list lost links, depth, weight and exposed clicks. Losing paths to routes with measured traffic requires review. Exposure is not a loss forecast.

### Track daily competitor exports and missing observations

Schedule `serpweft-ops market-history examples/market-history.json --inbox market --through 2026-01-03` with a private directory containing one authorized JSON export per file. Use distinct source IDs per day. Missing days exit 1. Gaps suppress daily comparisons. Rank opportunities pair your URL with the strongest observed rival.

### Measure citation coverage alongside ranking history

Add an optional market-history input as market in a geo-track panel. Matched dates, URLs, locales and devices show citation counts beside rank, without attributing changes to AI. Authorized inbox rows can supply answer instead of mentions. Exact brand matches are extracted locally. Set competitor_limit up to 20. Wilson bands describe sample uncertainty and assume independent prompts.

### Use verified framework manifests for source reviews

Pass the JSON result of `serpweft-ops frameworks` to `fix --review --sources`. Only verified same-origin mappings are accepted from a framework report. Each source still needs --allow-source. Plans distinguish conventions from manifests and include framework checks and shared template coverage.

### Rehearse approved source edits in a disposable checkout

See [the rehearsal guide](REHEARSE.md). A new local CLI verifies an approved candidate digest, source hashes, explicit scope and Git HEAD. It applies replacements only to a temporary copy, runs a separately chosen trusted check and discards the copy on either outcome. MCP stays read-only.

### Follow matched SEO experiments through day 28

Run `serpweft-ops follow-up examples/follow-up.json`. One registered cohort, three planned windows. Only mature, complete matched observations enter the analysis. A descriptive break-even scenario requires a reviewable revenue interval and explicit costs in the same minor currency units. Multiple windows are exploratory.

### Add reproducible mutation tests and framework repair trials

See [validation and pilot instructions](V15-VALIDATION.md). Hash-check documents, run the detector controls, exercise repair decisions across five layouts and prepare a blind review sheet. Controlled outcomes do not measure traffic improvement.

### SerpWeft 15

Use the new read-only `review_project_change` tool to review source ownership, prior outcomes and architecture changes in Codex or Claude Code. [Try the link simulator](https://tahaemree.github.io/serpweft/#simulate) and [rebuild your plans](https://github.com/tahaemree/serpweft/blob/v18.0.0/V15.md). Daily AI and market imports can share one scheduled run.

### Repair joint visibility reports

Combine organic leads and market exports in `geo-track`. Rows distinguish owned and competitor hosts. Inbox imports validate once and record a SHA-256 digest.

### Guard missing observation windows

Daily imports suppress stale opportunities and preserve observed deltas separately. Follow-up marks incomplete cohorts insufficient. GEO reports block unmatched market dates.

### Require evidence for lost paths

Project review blocks deeper paths with unknown traffic. Incidental link findings on untouched routes can clear alongside proven source repairs.

### Stream paired render evidence

Use `serpweft-ops render-review crawl.json --inbox DIR` with an authorized crawl, run_id and no inline captures. Each JSON chunk carries matching run_id and up to 200 captures (32 MB). Up to 100 hashed chunks, duplicate rejection and coverage by device.

### Extend critical route observation

Set `critical: true` in devices input for an eight-second observation ignoring premature ready signals. Omit settle_ms. Link targets and nofollow changes also require review. Later mutations remain possible.

### Diagnose scoped crawls over MCP

Set SERPWEFT_CRAWL_REPORT to a private crawl result (32 MB maximum). `diagnose_crawl(site_url)` checks page, frontier and sitemap scope and recommends recovery actions. Only the host can resume a crawl.

### Preflight provider batches

`serpweft-ops provider-batch batch.json` accepts budget_cents and 1–20 distinct items in provider format. Dry run first. Inspect jobs and supply SERPWEFT_APPROVE with execute=true for one ledger reservation. Failures stop the batch without refunding estimated charges. Estimates cannot guarantee vendor invoices.

### Collect authorized AI citation samples

Run `serpweft-ops geo-sample examples/geo-sample.json` to preview one public prompt. Use SERPWEFT_OPENAI_KEY, existing ledger settings, fresh SERPWEFT_APPROVE and execute=true only after reviewing cost and disclosure. Schedule one invocation per prompt. Save successful JSON in the GEO inbox. Source openai-api and device api represent the [Responses web search API](https://developers.openai.com/api/docs/guides/tools-web-search/). Locale is a prompt instruction. No answer text stored.

### Compare drafts against independent domains

`content-map` accepts optional benchmarks with authorized=true, url, query, headings and text. For the same normalized query it counts unique external hosts per missing term and compares headings and intent. Review recurring gaps editorially. No automatic insertion.

### Track SEO field changes between checks

`pulse` records the last 30 distinct versions per URL as field hashes. Each checked row shows changed fields and timestamps. Conditional 304 responses reuse history. Raw HTML stays out of the history.

### Recheck disposable builds before handoff

Use `serpweft rehearse --recheck` with the same --sources and --traffic inputs as the plan. A trusted verifier must rebuild public files inside the copy. Recheck regenerates evidence, rejects scope or finding regressions and returns a draft review checklist. No project push. Trusted checks execute with your permissions.

### Measure independent label agreement

`pilot` accepts a second_reviewer and second_verdict per field label (reviewer on the review, verdict on the label). It reports paired agreement and outstanding disagreements separately. Run `python scripts/render_scale.py` for the bounded two-device fixture.

### Connect project review, markets and measurement

Start with [the v16 guide](V16.md). Use `audit-project`, `plan`, `simulate` and `verify`. Compare scoped portfolios and matched traffic, seed authorized sitemaps, pin AI observations and schedule budgeted daily samples. Existing CLI names remain available. Missing evidence can now block a review.

### Normalize market and panel identities

Market history and portfolios match normalized hosts. GEO imports accept case differences while rejecting foreign panels.

### Separate daily changes and validate inputs before rehearsal

Use observed_change for nonconsecutive snapshots. Daily change requires adjacent dates. Missing redirect destinations are explicit. Rehearsal checks source mapping before running the verifier.

### Trace shared template effects

Review plans bind shared template coverage. A single approved template may explain fixes across its declared routes. Ambiguous edits and missing coverage stop review. Incidental link changes are listed separately.

### Observe network and DOM stability together

Devices now observes critical routes for 12.5 seconds by default. Set critical_ms from 8000 to 20000 with critical=true. Active network requests and recent DOM changes prevent a stable verdict. Check each observation limit.

### Discover links from verified rendered pages

Crawl accepts optional renders keyed by seed or discovered HTTPS URL with html_sha256 and dom. Only matching captures expand the queue under existing robots, host and depth limits. Chunked render-review isolates source drift and blocks incomplete evidence. Title changes require review.

### Run one host-approved crawl from MCP

Default MCP tools remain read-only. To enable run_approved_crawl, pin SERPWEFT_CRAWL_JOB to a private absolute JSON file and SERPWEFT_CRAWL_SHA256 to its exact digest. Set SERPWEFT_CRAWL_REPORT to a new private absolute path. Each output path permits one attempt. Only a permitted root property and watch host can run up to 20 requests. Review results with diagnose_crawl.

### Track competitor movements across markets

Market history adds observed keyword entries and exits, explicit losses, SERP features, referring-domain changes and rival overlap. Set a consistent optional city and country on each export. Omit competitors to discover hosts in authorized data. Missing rows never imply confirmed losses.

### Compare grounded AI sources by engine

Preview `serpweft-ops geo-sample examples/gemini-sample.json` for [Gemini Search](https://ai.google.dev/gemini-api/docs/google-search). Use SERPWEFT_GEMINI_KEY and existing cost approvals. API responses are hashed. GEO reports show prompt-level rival citations, mention evidence and review flags without storing answers.

### Prioritize content reviews with semantic evidence

Use `serpweft-ops content-map examples/editorial.json` for concept synonyms, repetition and age signals. Optional embeddings from one named local model compare pages for the same normalized query. Review consolidation when similarity is high. No automatic edits or external calls.

### Explain recurring incidents and revision history

Pulse now compares headings, description, links and copy signals. `serpweft-ops pulse-history page.json` accepts an authorized URL on a watch host and reads its last 30 snapshots and 100 events locally. Review open, repeated and resolved signals before paging an operator.

### Prepare an agent review bundle in one command

Run `serpweft autopilot . --allow-source index.html --base https://example.org --output ../review`. Optionally pass --edits containing a source-keyed map of sha256, before and after strings. Review candidate.json before using --candidate, --approve-sha256 and --trusted-check with a fresh output folder. Only successful rehearsals generate a PR draft. No automatic push, merge or deployment.

### Separate field validation from simulated pilots

`serpweft-ops pilot` adds independent_gate. It requires five production projects, 100 reviewed changes, 500 paired labels, critical recall at least 98%, false alerts below 2% of reviewed alerts and measured follow-up. Report rolled_back as a boolean on deployed changes. These are operator attestations, not automatic deployment permissions.

### Review agent changes in English and Turkish

Open index.html from autopilot to triage risk, inspect affected pages and follow the next review step. Rehearsals require the unchanged companion plan and export after.json on success. Existing MCP configurations stay read-only. [Migration and validation](https://github.com/tahaemree/serpweft/blob/v18.0.0/V18.md).

### v17.0.1 · Verify expected destinations and backlink summaries

A direct 200 now raises unexpected_redirect when a different final URL was required. SE Ranking summary arrays require one matching host. Flat legacy metrics remain supported.

### v17.0.2 · Keep opportunity scores tied to their market

Keyword comparisons now separate providers, locales and devices. Each score uses one dated volume and difficulty observation. Read metric_source and metric_date before combining reports.

### v17.0.3 · Check main headings and explicit sitemap coverage

Heading skips are evaluated inside main when present. For render-review supply sitemap_scope as an explicit list of observed URLs. Unobserved sitemap entries fail and both devices remain mandatory for selected URLs. Omitted pages remain listed separately.

### v17.1.0 · Discover dynamic links in authorized Chromium crawls

Use `serpweft-ops browser-crawl job.json` with Chrome and Playwright. See [browser limits](CAPTURE.md#authorized-browser-crawl) before enabling script execution. Reports compare both viewports and surface blocked dependencies.

### v17.2.0 · Resume interrupted crawls and select changes

For a single writer with run_id and SERPWEFT_CRAWL_DB, checkpoint_every saves the frontier every 1–500 page requests (default 50). Resume with the same job. `serpweft-ops crawl-diff comparison.json` accepts before and after crawl reports for one host. Only confirmed 404/410 responses count as missing. Review the ordered seeds before a new crawl.

### v17.3.0 · Collect comparable backlink counts

Preview ahrefs_backlinks and dataforseo_backlinks through provider or provider-batch with separate estimates. [Contracts and credentials](PROVIDERS.md#backlink-counts).

### v17.4.0 · Track competing URLs and ranked pages

Run `serpweft-ops market-history examples/market-history.json`. Inspect daily rank_bands, competing_urls and ranked_pages. Top 3 and top 10 count the best rank per observed keyword and host. Multiple URLs are investigation candidates. An absent URL may be outside the export.

### v17.5.0 · Compare grounded Claude and Sonar samples

Preview geo-sample with provider anthropic and a supported claude- model, or perplexity and sonar or sonar-pro. Use SERPWEFT_ANTHROPIC_KEY or SERPWEFT_PERPLEXITY_KEY. Only cited, completed outputs enter the API panel. Optional brand_aliases apply to imported answers. [Claude search](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-search-tool) and [Sonar](https://docs.perplexity.ai/api-reference/sonar-post) may charge for prompts and search.

### v17.6.0 · Compare search intent and repeated main sections

Run `serpweft-ops intent-audit examples/intent.json` with up to 200 same-host HTML pages and optional authorized queries per URL. Reviews use five-word Jaccard overlap ≥65% or a shared query. Pages under 20 main words are marked insufficient. No automatic consolidation.

### v17.7.0 · Run approved rehearsals in a restricted local container

Use autopilot --check-image sha256:IMAGE_ID alongside an approved candidate and external Python check. [Runner policy](SECURITY.md#container-rehearsal). Rehearsal evidence includes timeout or exit status without publishing raw logs.

### v17.8.0 · Review multiple sites in an offline bilingual workspace

Run `serpweft-ops studio examples/studio.json --output review.html` to explore page pairs and traffic without a server. Set language to tr or en. Keep the file private. Supply intent-audit output for each project plus optional same-host crawl, GEO panel and daily history.

### v17.9.0 · Separate signed field evidence from simulations

Use `serpweft-ops field-gate reviews.json` with an operator-controlled public key file. See [signed review protocol](PILOT.md#signed-field-evidence). Require paired reviews across ten projects, 100 changes, 1,000 labels and measured 28-day outcomes. Existing unsigned pilot reports remain exploratory.

### v18.0.0 · Bring search intent into agent review

Run `serpweft autopilot` with `--studio` and optional `--signals` to connect the private bilingual report to an approved plan. Configure `SERPWEFT_INTENT` alongside `SERPWEFT_PLAN` for scoped MCP evidence. Browser replay supports limited numeric examples. [Guide and migration](https://github.com/tahaemree/serpweft/blob/v18.0.0/V18.md).
