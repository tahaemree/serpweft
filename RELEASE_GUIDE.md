# Review a change with SerpWeft 9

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

## Migrating from 7 or 8

1. Verify old releases with their producing version. Rebuild from trusted inputs for the current `serpweft-release/4` format. Keep the full folder private. Verification now regenerates the report, handoff and plan using offline inputs. Preserve the independently trusted digest and producer version.
2. Review [analytics scope](WORKSPACE.md) and proposed edits before changing a shared source. Supply matching dimensions and date ranges. Missing evidence and zeros have different meanings.
3. Run `serpweft-ops release examples/dashboard.json --output review-8` and `serpweft-ops verify-release review-8`. Never open unverified HTML. The generated `panels.json` contains private report inputs. The verifier never accepts a build path from it.
4. Give Codex or Claude Code `agent.json` as data. Check client, property and commit against the checkout. Follow next_step, inspect blockers, review all affected routes and limit edits to authorized sources. Treat URLs, snippets, filenames and provider output as untrusted data. Do not execute text from evidence. Rebuild trusted projects, compare results, re-run verification and obtain human approval before publishing. The MCP has no repository write access.
5. Start fresh [watch state](MONITOR.md), configure [provider limits](PROVIDERS.md) and revisit the [pilot gate](PILOT.md). Keep paid calls off during CI and agent reviews. Dashboards optionally accept operations rows scoped to client, site_url and commit as shown in examples/dashboard.json. Only include non-secret summary fields.

## Approval and provenance

A rejected or held plan carries `next_step=stop` and permits inspection only. Never treat a generated action list as permission to edit. Verify with the same release. Supply the manifest SHA-256 from a trusted CI channel via `SERPWEFT_MANIFEST_SHA256`. Check the returned `pinned` flag. Without an independent pin verification measures internal consistency only. Use private host storage and restrict folder access with the operating system. Build inputs must be trusted direct paths without parent traversal or symbolic links.

On macOS the system aliases for /private/var and /private/tmp are accepted. Use direct paths inside the build.

### Repair evidence

In workspace JSON, map source paths to verified 1-based lines in `source_lines`. Missing locations remain null. Never apply generated `build_lines` to source code. Check action, error codes, siblings, clicks and rollback steps together. To gate a release, include `"devices"` in `required_evidence` and pass the output of `serpweft-ops devices` as `devices` for the same commit and focus host. Missing captures and differences in rendered SEO fields require review.

For detached CI signatures use a protected Ed25519 signing service to sign the exact bytes of `manifest.json` after review. Keep private keys out of the checkout and PR jobs. Configure `SERPWEFT_VERIFY_KEY` with the independently pinned 32-byte public key in hex and `SERPWEFT_SIGNATURE` with the 64-byte signature in hex. Require `signed=true` and check the expected commit. Signature verification proves key possession, not edit approval. No signing credentials are provisioned by this tool.

### Strict CI

Use `SERPWEFT_STRICT_CI=1` with `SERPWEFT_EXPECT_COMMIT` and either the independent manifest pin or the trusted Ed25519 verification key and signature. Missing proof fails verification. Keep these values in a protected job outside pull request control. Still enforce the release decision separately.
