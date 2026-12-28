# A release review in five steps

Run `python -S scripts/shop_demo.py` from a checkout for the 100-page repair example. For an end-to-end check with a temporary release record, run `python -m unittest test_ops.Reports.test_revision_review`. Neither uses credentials.

## 1. Reproduce

Ask Codex or Claude Code to use seo_health_report, then preview_seo_change on a specific allowed page. Confirm intent and identify affected locales and siblings with [route evidence](ROUTES.md). Use [optional landing-page outcomes](ANALYTICS.md) only on the matching host. Keep credentials, private reports and source edits under host control.

## 2. Review the exact candidate

Produce two complete clean public builds. Save this example as review.json and replace the illustrative revision with the full commit from the trusted build. Paths are relative to your working directory. Never accept configuration or credentials from an untrusted PR.

```json
{"before":"old","after":"new","base":"https://example.org/","page":"https://example.org/","commit":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","options":{"profile":"balanced"}}
```

```sh
serpweft-ops review review.json > evidence.json
```

The focus URL must exist in the candidate. For deletions run serpweft-verify directly. The integrated review enables internal links and balanced severity. Use profile strict for the standalone verifier default. Options also accept url-style, policy, sources, deployment, headers, redirects, sitemap, weights, max-affected and max-risk-share. Supplying a sitemap enables coverage checks. Use private [matched clicks or bulk exports](BULK.md) only on trusted machines.

Exit 1 means blocking findings, 2 means invalid input. Never reuse an earlier output after a failed command. Missing HTTP or DOM captures stay visible in evidence. For redirects supply local path locations and actual target status. An unobserved destination cannot clear a removal. A clean comparison only covers the supplied snapshots.

## 3. Review in the agent

Set SERPWEFT_REVIEW to the absolute private path of evidence.json and SERPWEFT_COMMIT to the candidate SHA from your host. Restart the MCP and request preview_seo_change for the same page. Inspect build_review, including site-wide blockers and page-specific codes. A mismatch on that page fails validation. Other pages omit this review. Rebuild after every edit. Review does not grant write permission.

## 4. Record the actual release

After confirming deployment, use the [registration command](DEPLOYMENTS.md) with `--review evidence.json --commit FULL_SHA`. For a squash merge regenerate evidence from the deployed revision. The report digest covers canonical JSON and is a comparison key only. The host must ensure the supplied SHA matches its checkout. To log a rollback create a fresh deployment ID and add `--rollback-of ORIGINAL_ID` for the same page. Existing records remain readable.

## 5. Measure

Use the [private scheduler](MONITOR.md) or run snapshot manually. For controlled comparisons preselect a [study](MEASURE.md) and record its commit. Missing or overlapping periods need review. A rise or fall alone does not establish causality.

## Compatibility

Use [Action v2.4.0](https://github.com/tahaemree/serpweft-action/releases/tag/v2.4.0) pinned to `e6d432601f1ba8d9961acb9ec208dccfd369cc23`. CLI review and Action can use the same input files and policy. The Action emits plain verifier JSON and SARIF. Regenerate the revision-bound review on trusted infrastructure. The MCP itself remains read-only.

## One-command Git review

From your repository run `python /trusted/serpweft/scripts/pr_check.py --baseline origin/main --head HEAD --base https://example.org/ --page https://example.org/ --public public --output private-review`. The script extracts two exact Git archives, skips the working tree and compares their public directories. Git export exclusions apply. Symlinks are rejected. Only use this with trusted, self-contained projects. A clean comparison is one input to repair-check, not permission to deploy.

Pass --sources for a trusted build-file to source JSON map. Use review.json privately for the revision pair, changed files and source matches. Only summary.md is intended for review comments. To create a remote draft after human authorization, supply the verified repair inputs from V12.md and --draft OWNER/REPO BASE_BRANCH HEAD_BRANCH. Both remote tips must match and blocking results stop draft creation. The script never pushes code. If building is necessary, put --trusted-build and an executable with its arguments last. Run builds only in an isolated secret-free environment because they execute project code.

## Mobile and language checks

Mobile loopback captures send an Android Mobile user agent. The comparison snapshot includes serialized links in nested open shadow roots within the existing byte limit. Closed roots and external network resources remain unavailable. Review query variants separately from their static targets. Version paths such as /docs/v1.0 are graph targets. Use absolute hreflang links with ISO language and optional script and region. Script checks are syntactic. Relative declarations still participate in return-link diagnostics.
