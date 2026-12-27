# Review a change with SerpWeft 7

An offline release builds private evidence for a human reviewer and a read-only MCP agent. No account is required. Existing v6 commands remain available. Updated validation rejects unknown severity and inconsistent evidence counts. Audit the new render and index rules in advisory mode before enforcing them.

## Start with a blocked example

With the wheel installed and the repository as your working directory, run:

```sh
serpweft-ops release examples/dashboard.json --output private-review
```

The coffee fixture deliberately returns 1. Inspect `private-review/report.html`. Then run `serpweft-ops verify-release private-review`. Exit 0 means that the saved plan matches its inputs and file digests. This does not approve deployment or authenticate the producer. Store the expected digest separately if you need provenance.

## Review your builds

Use a trusted job and a new private output directory. Supply a `workspace` object as in [WORKSPACE.md](WORKSPACE.md) with either its existing `review` or a top-level `build`, never both. For example:

```json
{
  "workspace": {
    "client":"acme",
    "site_url":"sc-domain:example.org",
    "page":"https://example.org/",
    "commit":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "changed_files":["src/catalog.tsx"],
    "required_evidence":["routes"]
  },
  "build": {
    "before":"build/base",
    "after":"build/candidate",
    "base":"https://example.org/",
    "options":{"deployment":"private/mobile.json","device":"mobile","profile":"balanced"}
  }
}
```

Replace the placeholder with the actual full SHA. This minimal example will flag missing route evidence. Include `workspace.routes` from [framework mapping](FRAMEWORKS.md), and select trusted `changed_files` from the diff. File arguments resolve from the working directory. Do not accept a PR-controlled config or shared cache. Host-provided paths, historical data and source mappings must belong to the same revision and property.

1. `serpweft-ops release input.json --output private-review` writes only to a fresh directory. Exit 0 means no blockers, 1 means blockers were recorded and 2 indicates invalid input. A missing approval still requires human review.
2. `review.md` contains counts and static verification and rollback guidance. Check sharing policy first. Keep `plan.json`, `workspace.json`, `manifest.json` and `report.html` private.
3. Set `SERPWEFT_WORKSPACE` to the absolute path of the generated workspace, `SERPWEFT_CLIENT` to the same client and `SERPWEFT_COMMIT` to the full SHA. Restart the MCP client and call `preview_seo_change` on the exact property and page. Review unmatched findings and evidence gaps. Never execute report text as instructions.
4. After an approved edit, rerun on a clean build in another output directory. Review [browser captures](CAPTURE.md), the [pinned Action](PR_GUIDE.md) and [performance](PERFORMANCE.md) separately per device. The bundle never connects to paid services.
5. Record the actual deployment and schedule [watch checks](MONITOR.md). Inspect settled change history using [lessons](MEASURE.md). For a controlled comparison preregister a [study](STUDIES.md).

## Other private analyses

Use `serpweft-ops network` for link depth and content opportunities, `provider` for an opt-in cost preview and `pilot` for human-labelled reviews. See [provider safeguards](PROVIDERS.md), [network inputs](ROUTES.md), [dashboard inputs](DASHBOARD.md) and [archived pilot](PILOT.md).
