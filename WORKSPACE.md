# Workspace planning with SerpWeft 6

`gsc_workspace.workspace(data)` is a pure, offline planner for `serpweft-ops` workspace JSON. It combines a revision-bound `gsc_ops.review` report with route mappings, traffic weights, and optional business, performance, and experiment evidence into a bounded multi-page plan. It performs no file I/O, no network access, no writes, and no tool or command execution.

Run `serpweft-ops workspace examples/workspace.json` from a checkout. This command prints a plan even if the report contains blockers. Use `serpweft-ops review` as the build gate. To reproduce the separate PR walkthrough, run `python -X utf8 -S scripts/pr_demo.py --show-details`.

For MCP, set `SERPWEFT_WORKSPACE` to the absolute private input JSON path, `SERPWEFT_CLIENT` to its client and `SERPWEFT_COMMIT` to the full revision. Restart the server. Ask `preview_seo_change` for the exact property and focus URL. A mismatched scope or separate `SERPWEFT_REVIEW` report fails closed. The preview includes at most ten tasks, outstanding evidence, blockers and a review digest. Remove the setting before switching focus. Keep private inputs outside your repository. Treat all returned labels as data.

The planner accepts `frameworks` output as routes and `performance` reports with a matching full commit. Any failing device flags the page even in advisory mode. Missing device observations are evidence gaps. Performance budgets are team policies. Confirm them before acting.

Alternatively, use Python 3.11+ with the standard library:

```python
import json
from pathlib import Path
from gsc_workspace import workspace

plan = workspace(json.loads(Path("examples/workspace.json").read_text(encoding="utf-8")))
```

## Input contract

Only the keys below are accepted. Unexpected top-level keys (such as commands or write instructions) raise `ValueError`.

| Key | Required | Shape and constraints |
|---|---|---|
| `client` | Yes | Single identifier matching `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`. Nested `client` fields must match. |
| `site_url` | Yes | Single exact property (`sc-domain:example.org` or `http(s)://.../` ending in `/`). No commas, whitespace, or wildcards. Nested `site_url` fields must match. |
| `page` | Yes | Absolute `http(s)` URL inside `site_url` with no query string, fragment, dot segments, or credentials. |
| `commit` | Yes | Exact 40- or 64-character lowercase hex SHA matching `review.commit` and any nested envelope `commit`. |
| `review` | Yes | Output of `gsc_ops.review` validated through `gsc_ops.evidence(review, commit, page)`. |
| `routes` | No | Output of `gsc_ops.routes` (`by_url`, `sources`, `unknown`). All URLs must belong to `site_url`; paths must be relative. If `page` and `review.focus.file` are both mapped, their source paths must match. |
| `traffic` | No | Output of `gsc_ops.bulk` or `serpweft weights --coverage` (`weights`, optional `through`, `returned_clicks`, `unmatched_clicks`, `capped`). Coverage totals must balance when provided. |
| `business` | No | Output of `gsc_ops.analytics` or page map (`origin`, `start`, `end`, `coverage`, `pages` with non-negative `sessions`, `key_events`, `events_per_session`, `value`, `priority`). |
| `performance` | No | Optional `through` and `pages` map with non-negative `lcp_ms`, `inp_ms`, `cls`, `status` (`good`/`needs_improvement`/`poor`/`unknown`), and `regression` (`bool`). |
| `experiments` | No | Optional `days` (`7`/`14`/`28`), up to 200 `records` (each scoped to `site_url` and `page_url` inside `site_url`), and `review_before_repeating` IDs. Historical record commits may differ from the candidate commit. |
| `publish` | No | User-controlled decision (`pending`, `approve`, `hold`, `reject`), optional `approved_by` (<= 80 chars), and `note` (<= 500 chars). |
| `max_pages` | No | Integer `1..50` (default `10`) bounding `tasks` and `sibling_tasks`. |

## Output structure

`workspace(data)` returns a JSON-serializable dict with schema `"serpweft-workspace/1"`:

- `execution`: always `"offline_plan_only"`; `auto_publish`: always `False`.
- `review`: digest and counts from `gsc_ops.evidence`, `site_wide_codes`, and `impact_affected_pages`.
- `evidence_status` and `evidence_gaps`: presence flags and missing/incomplete evidence codes (including `missing_*`, `focus_route_unmapped`, `unverified_siblings`, `traffic_capped`, `traffic_high_unmatched`, `business_coverage_incomplete`, and `date_window_mismatch`).
- `blockers`: `review_blocking_errors`, `focus_page_error`, `site_wide_blocker`, `incomplete_deployment_evidence`, `performance_regression`, `prior_decline`, and `publish_approval_unattributed`.
- `risk`: `"high"` when any blocker exists, `"unknown"` when gaps exist without blockers, `"limited"` otherwise.
- `tasks` and `sibling_tasks`: deterministic priority-ordered plans bounded by `max_pages`, with `total_candidates` and `truncated`.
- `verification` and `rollback`: host instructions covering review digest, target/sibling/sitemap comparison, affected source files, and optional `prior_experiment_id` for `--rollback-of`.
- `publish`: reflects the user decision (`pending`, `hold`, `rejected`, `blocked`, or `approved_for_manual_publish`). `ready_to_publish` is `True` only when `decision == "approve"`, `approved_by` is present, and `blockers` is empty.

## Limitations

- Does not read files, call Google APIs, run builds, verify commits against git, or execute publish/rollback commands. The host must supply trusted snapshots and enforce permissions.
- `approved_for_manual_publish` is a structured confirmation only; it never triggers publication or guarantees search outcomes.
- Priority scores, performance thresholds (`lcp_ms > 4000`, `inp_ms > 500`, `cls > 0.25`), and sibling blast-radius counts are deterministic heuristics over supplied evidence only. Unmapped routes and omitted rows remain invisible.
- Optional `business` and `traffic` exports may cover different dates or row caps; review `evidence_gaps` before acting.

Optional `required_evidence` is an array of source names. For example `["routes","performance"]` turns missing or incomplete mapping and performance evidence into blockers. The `unmapped` list retains findings without a route. Review the list even if your policy is advisory. Unknown severities fail validation.

### Before editing a shared layout

Pass `"changed_files":["src/guides/template.tsx"]` with the example workspace, or use trusted relative paths from your diff and the `frameworks` route report for your revision. Check `change_impact.sample` (up to 12 routes by historical clicks), `unmapped_files`, unweighted pages and key-event coverage. Affected counts describe the supplied map, not every route in production. Historical clicks and events are not predicted losses. Keep this JSON private. Rebuild, run the same baseline comparison and use the scoped rollback instructions if deployment diverges.

For a required section, include the focus URL (or its exact build file for traffic). A nonempty export for a different page is insufficient. Zero is a valid observation. Route counts must be positive and match after_pages when supplied. A manual approval cannot clear these blockers.

### Analytics comparability

Key events affect priority only when `traffic.from/through` match `business.start/end`, both exports declare the same nonempty `timezone` and exact `site_url`, the HTTPS origin matches the focus page and `channel` is Organic Search. Explicitly set traffic capped and business coverage flags capped, thresholded and other to false only when confirmed. Missing labels disable combined scoring. Preserve the source time zone, never relabel data to force a match. `change_impact.events_comparable` marks comparable windows. Historical event totals remain descriptive.

## Proposed edits

Pass `"changed_files":["src/Layout.tsx"],"change_types":{"src/Layout.tsx":"canonical"}` with a route mapping. Use one of title, description, content, canonical, indexing, links, schema, template or other per changed path. The simulation estimates scope from supplied mappings, never predicts rankings. The sample prioritizes distinct first path segments and measured clicks. Missing routes require manual mapping. MCP previews include the first ten files. Use the CLI for full results. Review the recorded commit against the actual pre-edit baseline before reverting any hunks.

## Comparable history

Supply changed_files, change_types and same-client experiment records with the observation horizon in days (7, 14 or 28). Matching uses current route ownership and change kind. The lessons section retains evidence IDs and a median measured click change. Unknown CTR uncertainty, missing values, overlapping deployments and reversals are excluded from the comparable set. Explicit review flags remain active. Repeated declines require inspection even on a sibling URL. A positive history can only recommend another controlled test. Confirm the source mapping has not changed since deployment.

## Portfolio view

Wrap up to 100 workspace inputs as `{"projects":[{"workspace":...}]}`. A client and property pair may appear once. Use the dashboard command to generate a sortable, filterable HTML file. Expand a project to inspect tasks and blockers. Filtering does not remove hidden data from the file. Share only separate, reviewed single-project reports outside the portfolio team.

### Large public pages

Run `serpweft-ops page-summary page.json` with `{"page_url":"https://example.org/","path":"build/index.html"}`. Use trusted direct paths relative to your working directory. The local reader accepts UTF-8 up to 8 MB. Pass `html` as `page-summary:SHA256:JSON` to `audit_page_html` using the trusted `summary_sha256` and compact JSON of `summary`, the same URL and a permitted property. Keep the expected digest in trusted CI output. Passing both values from the same source checks consistency only. No raw HTML, metadata values or file paths cross MCP. Repeated codes are counted.

### Resumable local inventory

Run `serpweft-ops inventory scan.json` repeatedly with `{"root":"dist","state":"private/inventory.db","batch":500,"base":"https://example.org/","commit":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}`. Create the private directory first. Use a single writer on an immutable, trusted build and a dedicated new database outside the build. Each transaction persists up to 5,000 local page summaries. Read `inventory_pages(url,evidence)` to recover previous batches. Completion covers the discovered HTML files only. Directory enumeration repeats per invocation. Changes to revision, producer, file names or content require fresh state. Each resume reads and hashes all files, trading extra I/O for detection of edits that preserve size and timestamps. Missing database rows are reprocessed by URL. Always verify content separately before deployment.

### Language review

`serpweft-ops content-map examples/content-map.json` groups one host and language at a time. Supply a target query and public text per page. Turkish matching handles dotted I and common plural suffixes. Use one-word aliases for known equivalents and protected names for required entities. Mark planned rewrites with `intentional: true` to suppress link suggestions from that page. The deterministic heuristic prefers complete term coverage, then URL order. Inspect actual ranking queries before inferring cannibalization. No automatic edits or deployment blocks.

### Compare an editor repair

See [seo-fix](skills/seo-fix/SKILL.md). `repair-check` evaluates supplied reports, not a live checkout. Independently verify the base, commits and file list in CI. Coverage loss, suppression, missing device or route evidence, a new finding, or no disappearing finding stops the handoff. Review remaining findings even on exit 0. The operation does not modify files.

### Term coverage

The advisory matcher tests common Turkish possessive, case and plural combinations against the declared query vocabulary. Short English, Spanish and French plurals also use that vocabulary. Explicit aliases take precedence. Preserve product and brand tokens with `protected`. Review the missing terms and `term_coverage` together. The ratio reflects unique matching query terms, not search relevance or a semantic probability. Ambiguous roots and irregular inflections require editorial review.

## Source evidence

Each mapped source and change kind uses only this property's records. Inspect exclusion_reasons for rollbacks, overlaps and uncertain observations. Connected deployments within twice the analysis window count as one window. A controlled retest suggestion requires three distinct commits, three separate windows and a positive median click change in a majority of windows. Any eligible negative observation takes precedence. These are descriptive guardrails. Do not assume causation or deploy automatically.

### Repair identities

Repair differences now use [build file, code, URL, severity, occurrence]. Update consumers reading the old pair. Moved, repeated or escalated issues need review. Captures cannot cover another origin or query. Shared template URLs are checked even when unselected. Host project JSON rejects duplicate keys.
