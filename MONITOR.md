# Private monitoring

After publishing, use `serpweft record --help` to register the actual revision in a persistent GSC_EXPERIMENTS_DIR. Run the following once daily on a trusted host with the same profile, allowlist and private directory. Use cron or Windows Task Scheduler. No service is installed automatically.

```sh
serpweft monitor --site sc-domain:example.org --id launch1
```

One invocation per deployment. The day after each window closes in Pacific time, the next tick attempts the 7, 14 and 28 day measurements. Missing or unsettled results stay pending for a later run. Overlapping releases are marked confounded. Saved windows skip network reads. Preserve the directory between runs. Do not expose production credentials to PR code.

For daily alerting feed final clicks for five matching weekdays into `serpweft-ops alerts daily.json`. Optional review is the verifier JSON. Route the alerts array to a trusted local scheduler or job summary. No outbound notifications are sent. A drop of at least 30% and 10 clicks from a prior four-week median of at least 20 triggers review. Check holidays and completeness first.

```json
{"through":"2026-01-29","clicks":{"2026-01-01":90,"2026-01-08":90,"2026-01-15":120,"2026-01-22":100,"2026-01-29":50},"review":{"blocking":0}}
```

### Deployment drift

Set `SERPWEFT_WATCH_HOSTS=example.org` on a trusted scheduler, outside PR code. Run `serpweft-ops watch watch.json` once or schedule `python scripts/watch_release.py watch.json private-state.json` every 5 minutes on a persistent runner with SerpWeft installed. Use one writer, separate private state per release and your actual timestamp with timezone.

```json
{"commit":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","published_at":"2026-01-01T12:00:00Z","budget":1,"pages":[{"url":"https://example.org/","canonical":null,"indexable":true,"title":"Example Domain"}]}
```

The helper supplies `previous` from the last result. On GitHub Actions use a trusted scheduled workflow and persistent private storage. Exit 1 for new incidents, indexed by page position. Repeated incidents are retained. A late first run marks the earlier checkpoint missed. No service installed. Up to 20 approved public HTTPS pages per check, no redirects, queries or JS. Use `alerts` for settled traffic anomalies and `--sitemap-coverage` for build coverage. This checks directives, not actual index membership.

[Opt-in GitHub Actions example](examples/watch-release.yml) uses no service credentials. Copy into a trusted repository’s workflows and set repository variables `SERPWEFT_WATCH_HOSTS` and `SERPWEFT_WATCH_JSON` for the latest release. Pin checkout to a reviewed full SerpWeft commit before production. Stateless runners use two 15-minute windows. Delayed schedules can miss a window, and manual repeats may duplicate alerts. Use the persistent helper above when deduplication or catch-up matters. Do not put private URLs into a public repository variable.

## Persistent watch in 8

Archive old state. Use the single-writer helper with the same file for subsequent runs. Set `checkpoints` per release or page to an ordered subset of [5,15,60,1440,10080,20160,40320] minutes. Defaults are [15,1440]. Poll every five minutes for retries. The latest due checkpoint supersedes older missed observations. Unobserved, 429 and 5xx responses get at most two retries with five and fifteen minute delays. Inspect states for each page. The budget caps requests per invocation. Each page can consume up to three observations per checkpoint. No scheduler is installed automatically.

## Prioritized monitoring

Run `serpweft-ops watch-plan input.json` with sitemap (local urlset path), commit, published_at and optional clicks keyed by URL. Set SERPWEFT_WATCH_HOSTS first. Save each batches entry as a separate watch configuration. Review the self-canonical, indexable defaults. Use one state file per batch. The last 100 observations are retained. Set max_redirects on a page to 1–3 and expected_final to the exact final same-host URL. Budget for every hop. No paid APIs are called.

Only the scheduled helper sends count summaries when explicitly configured. Set SERPWEFT_NOTIFY to slack or discord with SERPWEFT_WEBHOOK in a trusted environment, or email with SERPWEFT_MAIL_FROM, SERPWEFT_MAIL_TO, SERPWEFT_SMTP_HOST, SERPWEFT_SMTP_USER and SERPWEFT_SMTP_PASSWORD for TLS on port 465. No destinations are configured by default. Failed delivery leaves the checkpoint uncommitted. Use a single writer. To assess JavaScript, compare loopback capture artifacts per device separately.

### Response identity

Set `required_text` to a stable public page marker (1–256 characters, case-insensitive substring of source HTML). A missing marker or likely login, challenge or unsupported client title produces `suspected_interstitial` with `unobserved`. Review the fetch manually. Never change indexing directives based on a blocked response. A legitimate login page can also trigger this heuristic.

### Cross-release incidents

Optionally supply `previous_sitemap` to watch-plan for added and removed URLs. Start fresh state for new batches. Each watch page accepts `clicks`, expected HTML `alternates` (lowercase language to resolved URL), and a list of expected JSON-LD `schema_types`. An empty map or list expects none. Checks compare exact sets. `priority` ranks incident keys by clicks. Archive each watch result privately. Run `serpweft-ops incident-history` with `{"reports":[...]}` in time order. Only fresh observations open or resolve events. Missing, blocked and unreachable pages cannot close an issue. First observed deployment is not proof of cause. URL hashes are pseudonymous. Do not publish them.

For known English, Turkish, French, Spanish and German challenge titles, the monitor checks the whole label rather than a generic prefix. Sign-in screens also need a form or frame. These rules are intentionally bounded. Configure a stable public marker for custom challenge pages. Review unobserved pages manually.

### Authorized public crawl

Set `SERPWEFT_WATCH_HOSTS` to your exact public host and run `serpweft-ops crawl input.json`. Example input for a host you control:

```json
{"host":"example.org","authorized":true,"seeds":["https://example.org/"],"budget":25,"depth":2,"delay_ms":1000}
```

Only use this for public, read-only sites you may crawl. No credentials. Request budget 2–5000 includes robots and redirects. Minimum interval 500 ms. A missing robots file (404) permits crawling. Other failures to load policy stop the operation. The crawler respects applicable path rules and excludes off-host, query, fragment and nofollow traversal. Access challenges, 429 and server errors stop the batch. Review stop, pending, queue_limit, disallowed and truncated before interpreting results. Limits are 50,000 queued URLs and 2,000 links per page. Include a local `sitemap`, `commit` and `published_at` to list unreached candidates. Limited reachability is not proof of an orphan. Use devices separately on trusted isolated builds for JS and private staging.

### HTTP parity

The observed redirect graph records final_url, with null for cycles. Broken links retain the originally linked URL. Check state and stop before treating a missing destination as healthy. Header canonicals participate in grouping. HTML honors the HTTP charset with UTF-8 as the default.

## Durable monitoring

Copy examples/pulse.json privately. Configure an approved host in SERPWEFT_WATCH_HOSTS, set authorized only with permission, and point SERPWEFT_PULSE_DB at an absolute SQLite file in a private directory per project. Schedule `serpweft-ops pulse private.json` every minute on an always-on runner. Use one runner per DB. Each invocation reads the supplied active queue and persists progress, pauses, validators and event history. Use the events table for the timeline. Retain or remove old databases according to project policy.

New or changed expectations go first, then overdue pages, with larger priority breaking ties. Budget includes robots.txt. A 304 retains existing findings. HTTP 429 or service failures pause the host using Retry-After or a 15-minute fallback. No redirects followed. Exit 1 signals new alerts, disallowed paths or deferral. Inspect pending and checked even on exit 0. An unchanged open incident does not re-alert. The process does not install a scheduler.

## Scheduled pulse

Use one writer and an absolute SERPWEFT_PULSE_DB on a persistent volume. Restrict access to the scheduler user. Set SERPWEFT_WATCH_HOSTS to your approved domain list. Example cron entry with environment supplied by the host

    */15 * * * * /opt/venv/bin/serpweft-ops pulse /private/watch.json >>/private/events.log

Rotate the private log. Exit 1 can indicate an incident, policy pause or retry. week counts opened and resolved events over the previous 604800 seconds. Delivery needs both SERPWEFT_PULSE_NOTIFY=1 and SERPWEFT_NOTIFY. The first send includes outstanding historical events, up to 1000 per tick. Delivery is at least once. A crash after sending can repeat a count. No URL is included in the notification.

## Resuming crawls

Set an absolute private SERPWEFT_CRAWL_DB. Choose a fresh run_id per snapshot and serialize writers. The checkpoint stores page summaries and URLs after a completed invocation. Reusing the ID continues the queue after refreshing robots. An interrupted invocation may repeat its unfinished tick. Review stop and honor service backoff before restarting. Rotate the database under your retention policy. Broken 404/410 edges remain in broken. Server errors and loops appear in failed_links.

## Crawl budgets

Use `serpweft-ops crawl-many jobs.json` with a sites list of one to four individually authorized crawl inputs on distinct hosts. Parallelism is across hosts. Use unique run_id values with a private SERPWEFT_CRAWL_DB and a single scheduler process. A 5xx pauses the host and rotates the failed page to the back on the next eligible tick, with quarantine after three attempts. A 429 preserves the URL at the front. Respect deferred_until. An empty result during a pause is incomplete. A checkpoint can discover 100,000 URLs over multiple bounded invocations. Watch memory, storage and the incomplete field before interpreting coverage.

## Daily AI visibility

Keep the baseline panel outside a private inbox of authorized JSON exports. Use the same domain and brand in each export with observations as in examples/geo-track.json. A daily scheduler can run `serpweft-ops geo-track panel.json --inbox inbox --through 2026-01-31` with the last finalized day substituted. Use a rolling year. The command reads at most 366 regular JSON files totaling 100 MB. Missing observations cause exit 1. Each daily sources field shows the top 20 hosts by distinct answers. Treat a decline of at least 20 percentage points on at least ten matched prompts in two consecutive complete days as a review alert, not a significance test. Protect stdout as private data.
