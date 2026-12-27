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
