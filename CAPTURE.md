# Local and CI Browser Capture

`gsc_capture.py` is an optional, loopback-only capture CLI that writes two separate JSON files:

1. A `gsc_deployment.py`-compatible deployment evidence file (`--deployment-out`) containing only `status`, `location`, `robots`, and rendered `html` keyed by exact path.
2. A separate diagnostics file (`--diagnostics-out`) with UTC timestamps, viewport profile, sanitized allowlisted headers, same-origin redirect chains, initial HTML vs rendered DOM SEO comparison metadata, redacted console/network failure counts, optional screenshot references, and explicit per-route `captured`/`failed` states.

Playwright is never required to import `gsc_capture.py`, run `serpweft-verify`, or import already captured JSON.

## Capture from a local dev server (optional Playwright)

Playwright is an optional dependency and is not installed or bundled by SerpWeft. If you choose to install it in a separate local or CI environment, point `gsc_capture.py` at an already-running loopback HTTP dev server:

```sh
python gsc_capture.py \
  --origin http://127.0.0.1:4173 \
  --path / \
  --path /old/ \
  --path /new/ \
  --device mobile \
  --screenshot-dir ./screenshots \
  --deployment-out ./deployment.json \
  --diagnostics-out ./diagnostics.json
```

Then pass the deployment file to `serpweft-verify`:

```sh
serpweft-verify \
  --base https://example.com/ \
  --before ./dist-before \
  --after ./dist-after \
  --deployment ./deployment.json
```

You can also list paths in a UTF-8 text file via `--paths-file routes.txt` (one same-origin path per line; blank lines and `#` comments are skipped).

## Import already captured JSON (no Playwright)

Use `--import-json` to normalize and validate already captured evidence without installing Playwright:

```sh
python gsc_capture.py \
  --origin http://127.0.0.1:4173 \
  --import-json ./captured.json \
  --deployment-out ./deployment.json \
  --diagnostics-out ./diagnostics.json
```

Two input shapes are accepted:

1. **Structured capture bundle (`schema_version: 1`)** with `pages`, optional `origin`, `device`, `captured_at`, and per-page `path`, `state` (`captured` or `failed`), `error_code`, `status`, `location`, `headers`, `redirect_chain`, `first_html`, `dom`, `console`, and `network`:

```json
{
  "schema_version": 1,
  "origin": "http://127.0.0.1:4173",
  "device": "desktop",
  "captured_at": "2026-12-27T16:00:00Z",
  "pages": [
    {
      "path": "/old/",
      "state": "captured",
      "status": 301,
      "location": "/new/",
      "redirect_chain": [
        {"path": "/old/", "status": 301, "location": "/new/"},
        {"path": "/new/", "status": 200, "headers": {"content-type": "text/html"}}
      ],
      "first_html": "<title>Old</title>",
      "dom": "<title>New</title>",
      "console": {"error_count": 0, "warning_count": 0, "page_error_count": 0},
      "network": {"failed_count": 0, "http_error_count": 0}
    }
  ]
}
```

2. **Existing `gsc_deployment.py` JSON map** (`{"/": {"status": 200, "robots": "...", "html": "..."}}`). Because that format does not contain initial HTML, console counts, or network counts, diagnostics records `first_html_available: false`, `console: null`, and `network: null` instead of fabricating zero counts.

## Options and bounds

| Option | Default | Allowed range / values |
|---|---|---|
| `--origin` | required | Explicit `http://127.0.0.1[:port]`, `http://localhost[:port]`, or `http://[::1][:port]` (no path, query, fragment, or credentials) |
| `--path` | repeatable | Same-origin path starting with `/` (no `//`, query, fragment, backslash, whitespace, or dot segments) |
| `--paths-file` | optional | Regular UTF-8 file (max 1 MB, no symlinks) |
| `--device` | `desktop` | `desktop` (1280x720) or `mobile` (390x844, touch) |
| `--wait-until` | `load` | `load`, `domcontentloaded`, or `networkidle` (browser mode only) |
| `--screenshot-dir` | optional | Non-symlink directory for viewport PNGs (browser mode only; deterministic hashed filenames) |
| `--overwrite` | off | Allow overwriting existing regular output files (symlinks are always rejected) |
| `--timeout-ms` | `10000` | `500`–`60000` |
| `--total-timeout-s` | `120` | `1`–`600` |
| `--max-pages` | `25` | `1`–`100` |
| `--max-redirects` | `10` | `0`–`20` |
| `--max-html-bytes` | `2000000` | `1024`–`5000000` |
| `--max-total-bytes` | `20000000` | `1024`–`40000000` (kept below `gsc_deployment.py`'s 50 MB limit) |
| `--max-requests-per-page` | `200` | `1`–`500` |
| `--max-screenshot-bytes` | `5000000` | `1024`–`10000000` |

## Safety and redaction

- Uses a fresh Playwright browser context per run (`service_workers="block"`, `ignore_https_errors=False`, `accept_downloads=False`, `bypass_csp=False`, no persistent profile, no `storage_state`, no `http_credentials`, and `--no-proxy-server`).
- Clears cookies before every route and aborts requests carrying `authorization`, `proxy-authorization`, or `cookie` headers or URL userinfo.
- Blocks all non-same-origin requests via `context.route("**/*", ...)`.
- Never writes raw console messages, page error text, exception strings, `Set-Cookie`, non-allowlisted headers, or URL query strings into diagnostics JSON. Only allowlisted response headers (`content-type`, `content-length`, `location`, `x-robots-tag`, `link`, `cache-control`, `vary`, `content-language`, `x-content-type-options`, `etag`, `last-modified`) are retained, with `location` reduced to a same-origin path and URLs inside `link` redacted.
- Diagnostics stores SHA-256 digests, byte counts, finding codes, and changed field names for `first_html_vs_dom` rather than duplicating raw HTML or title/description/H1 text.
- Output files refuse symlinks and refuse to overwrite unless `--overwrite` is passed. `--deployment-out` and `--diagnostics-out` must be distinct files.

## Exit codes

- `0`: All routes finished with `state: "captured"`. Note that HTTP 4xx/5xx responses are still valid observed evidence (`http_error: true`, `summary.http_error_routes` incremented); run `serpweft-verify --deployment` to fail builds on HTTP errors or SEO regressions.
- `1`: One or more routes finished with `state: "failed"` (for example timeout, navigation error, external redirect blocked, redirect loop/limit, non-HTML 200 response, size/time limit exceeded, screenshot failure, or an imported `failed` entry). Outputs are still written so failures can be inspected.
- `2`: Invalid CLI arguments, origin/path/import validation failure, unsafe output path, or missing optional Playwright when browser capture was requested.

## Limitations

- Remote URLs, HTTPS origins, authenticated apps, cookies, and service workers are intentionally unsupported. Do not point this tool at untrusted servers or production accounts.
- `127.0.0.1` and `[::1]` are literal loopback addresses and are preferred over `localhost`, which depends on local host resolution.
- Redirect interception relies on Playwright Chromium's `context.route` behavior plus post-navigation checks on `response.url` and `request.redirected_from`. Only capture trusted local dev servers.
- Local dev servers that inject `http://127.0.0.1:<port>` into `<link rel="canonical">` will trigger `render_resolved_canonical_mismatch` when compared against a public `--base` URL in `serpweft-verify`. Captured HTML is intentionally not rewritten.
- Initial HTML vs DOM comparisons reuse `gsc_page.inspect_markup` offline. Only a single device profile (`desktop` or `mobile`) is written per `--deployment-out` run; run separate commands with separate output paths to compare mobile and desktop.
- Screenshots capture the configured viewport (`full_page=False`, `animations="disabled"`) and store only basenames in diagnostics JSON.
- Output validation in `gsc_deployment.py` checks `status_observed` only for non-null status integers, rejects backslashes and non-printable characters in routes/locations, and treats rendered `noindex`, `canonical_differs`, or `multiple_canonicals` on a redirect destination as `redirect_bad_target`.

Use `serpweft-capture` after installation. Install `playwright>=1.48` separately with `python -m pip install playwright` and `python -m playwright install chromium`, or set `SERPWEFT_BROWSER_CHANNEL` to `chrome` or `msedge` to use an installed browser. [Browser setup](https://playwright.dev/python/docs/browsers). Only capture trusted local builds on an isolated runner with external egress disabled. Browser routing is not an isolation boundary. Do not load authenticated profiles or publish diagnostics, rendered HTML or screenshots without reviewing them.

Review each captured device separately with `serpweft-verify --device mobile --deployment mobile.json ...`. Counts on render losses describe the original set and surviving items, not new additions. Static line labels fall back to line 1 when the removed element cannot be located. A link loss in balanced mode is a prompt to confirm navigation intent. Captures never execute arbitrary public pages.

### Device evidence

Use `serpweft-ops devices devices.json` with `{"origin":"http://127.0.0.1:8000","paths":["/"],"commit":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","settle_ms":250}`. Use your build revision. Each of four sessions fetches the source anew. Inspect `*_source_changed` before attributing any difference to JavaScript. Compare parsed, rendered and device deltas. Missing, redirected or non-200 pages block completeness. A complete observation can still contain regressions. This runs trusted local site code and requires Playwright. Use an isolated runner.

### Device stability

The devices operation samples the scripted DOM again after 5,000 ms by default. Supply `settle_ms` between 0 and 5000. Zero disables the second observation and produces unmeasured status. A late SEO change or missing observation blocks completeness. Inspect `*_late_fields`, source instability and the cross-device diff separately. Changed links, nofollow sets, language, alternates and copy counts are reported without raw page text. Two matching samples cannot guarantee future stability. Use smaller batches if the deadline is reached.

Open shadow roots expose links, headings through h6 and paragraphs. A route change during --settle-ms (0 to 5000 ms within timeout) yields route_change_during_settle. A stable sample cannot rule out later changes. External requests stay restricted.

The devices operation defaults to adaptive observation from 3750 to 5000 ms. Only a trusted preview marking html with data-serpweft-ready="true" after hydration may finish before 5000 ms. An explicit pending signal blocks at timeout. A quiet 750 ms interval is required. A changing document at the deadline is unstable. An explicit settle_ms selects a fixed delay. The standalone capture CLI retains its explicit --settle-ms setting. Open shadow images and headings are projected into the captured body, never into the head. Closed roots and later timers remain outside the observation.

## Authorized browser crawl

Use a dedicated, unprivileged runner without secrets for sites you are authorized to inspect. Install Playwright and Chrome. Pin SERPWEFT_WATCH_HOSTS to the host. Run `serpweft-ops browser-crawl job.json` only after reviewing the scope.

```json
{"host":"example.org","authorized":true,"execute_scripts":true,"seeds":["https://example.org/"],"budget":8,"asset_budget":10,"settle_ms":2000}
```

The regular HTTPS crawler checks robots and feeds each response to a fresh offline Chrome context at widths 1440 and 390. The operator-side fetcher may load same-host JS and CSS without queries, up to 60 additional assets per run (default 10), with the same delay and robots policy. Page budget includes robots and is capped at 50. No saved sessions or service workers. API calls, third-party assets, images and fonts are blocked. Layout numbers are approximate. A scroll probes lazy content after 500–20000 ms. New links enter the normal bounded queue. Check asset_stop, blocked requests, layout and changes before interpreting results. Review returns exit 1. An unavailable price or catalog in replay needs a separate live check. Browser routing alone does not isolate untrusted code. No browser execution is exposed over MCP.

### Optional checks in replay

Set `probes` to a mapping from an approved seed URL to up to five steps. Use `{"expect":"Basic plan"}` for a case-sensitive visible substring or `{"id":"amount","number":"100","expect":"120.00"}` for a visible numeric example outside a form. Use only public calculator fixtures without personal data. The test never submits a form. The initial DOM and link set are collected before the interactions. Blocked dependencies can make checks inconclusive. Test the actual policy separately in an authorized browser. Output contains ordered statuses instead of the entered values.
