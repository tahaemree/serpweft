# Validation before enforcement

## Archived pull requests

[Manifest](examples/pilot-manifest.json) and [per-PR results](examples/pilot-results.json) cover 8 [Chrome samples](https://github.com/GoogleChrome/samples), 14 [MDN DOM examples](https://github.com/mdn/dom-examples) and 14 [MDN Learning Area](https://github.com/mdn/learning-area) merged PRs. We selected the first modified HTML path per PR in a recent merged sample, using baseRefOid and merge commit. Merges can include unrelated changes. Static input only. We did not run third-party scripts, builds or pages.

For each pair, compare the single HTML file as index.html under a synthetic origin. The 36 unchanged controls emitted no regressions. All 36 natural pairs also had no regression signals. There were no independent adjudications, so this does not establish precision. On the after HTML, independently prepend a noindex meta element or an instant meta refresh. 72 of 72 targeted signals were observed. This narrow sensitivity check does not measure browser behavior, other rules or actual rankings.

For reproduction, retrieve the public file at the manifest repository, path and old/new commit. Store unmodified bytes in a private directory under their respective old_sha or new_sha SHA-256 filenames. Run `python -B -S scripts/pilot_replay.py /private/input examples/pilot-manifest.json`. The runner verifies digests. No site content is distributed.

## Consented production study

Start in advisory mode on documentation, JS and multilingual store projects. Record every PR including quiet ones. Have a reviewer label every proposed block and known missed critical issue. Keep a separate file for controlled mutations. Use `serpweft-ops pilot input.json`.

```json
{"reviews":[{"project":"docs","pr":"42","seconds":39,"followup":"pending","labels":[{"id":"a","verdict":"confirmed"}]}]}
```

Allowed labels are confirmed, false_alarm, intentional and missed. Intentional blocks count against precision. Recall requires an independent inventory of missed defects. Use pending, not_deployed, due or measured for the 28-day checkpoint. Only due and measured enter follow-up coverage. Review the raw numbers alongside targets of 5 projects, 100 PRs, 200 human labels, at least one mature follow-up and 95% block precision. A sample-size flag never authorizes enforcement. No private production data was used for the archived replay.

## Expanded replay

Repeat the command above with [the larger manifest](examples/pilot8-manifest.json). [Results](examples/pilot8-results.json) cover 125 pairs from seven repositories, taking at most 30 per repository from the latest 200 merged PRs with an HTML file containing both additions and deletions. One natural signal awaits adjudication. All 250 seeded signals were caught and 125 unchanged controls produced zero alarms. Never submit these as human labels.

The review candidate gate also requires 200 evaluated blocks, at least 95% point precision, complete follow-up of mature cases and no known misses. Inspect both Wilson 95% intervals and clustering by project before any enforcement decision. The intervals assume independent observations.

## Selecting controls

Use `serpweft-ops match examples/match.json` with the same four consecutive complete pre-release weeks ending at baseline_end for every page. Mark overlap, algorithm_update or prior_decline true to exclude affected pages. Inputs under 40 clicks are excluded. Within the same segment, keep edges with total absolute weekly differences divided by treatment total up to 20%. The assignment maximizes pair count before minimizing aggregate distance. URL sorting makes ties reproducible. These are screening heuristics. Inspect the unmatched population, check holiday effects and register the power plan separately. Five pairs only unlock power review.

## Version 9 validation

The [expanded manifest](examples/pilot9-manifest.json) covers 528 distinct merged PRs with one HTML path per pair, selected for additions and deletions. Follow the reproduction steps above with `examples/pilot9-manifest.json`. The [results](examples/pilot9-results.json) show 1,056 of 1,056 independent noindex and instant redirect injections detected and zero alerts on unchanged controls. Five natural pairs triggered signals. They lack independent labels. Selection favors public HTML examples and excludes many application builds. A 500-case human review and a 28-day outcome study remain open.

A separate public HTTP smoke test returned 131 usable HTML responses from 154 requests. The rest included 19 redirects, two forbidden responses and two processing errors. All 131 intentional title mismatches were detected. In a separate offline lexical test, 129 of 130 title swaps produced advice. The gohugo.io case did not. Unchanged copies produced no advice. These tests do not measure semantic relevance or ranking effects.

A synthetic planning run with 100,000 candidates sharing a source took about 2.24 seconds locally. We checked candidate and sibling counts. This measures a single planning workload, excluding crawling and rendering.

### Field readiness

In `serpweft-ops pilot` set `production: true` only for consented production reviews. Include a private pseudonymous `reviewer` and `rule` on every label. The `field` result counts these reviews separately and reports per-rule false alert share among alerts, miss share among adjudicated positives, and Wilson intervals. A review candidate requires five projects, 100 reviews, 500 labels, at least 95% point precision, no known misses, one measured 28-day cohort per project and no overdue follow-ups. Human attestations are not independently authenticated. Existing readiness summarizes the historical sample only. No score enables automatic deployment.

## Signed field evidence

`serpweft-ops field-gate reviews.json` reads an operator-controlled absolute `SERPWEFT_REVIEW_KEYS` file. Map reviewer IDs to hex raw Ed25519 public keys. Each pilot row must have `production: true`, `simulated: false`, lowercase commit ID, ISO dates `deployed_on` and `measured_on` at least 28 days apart, measured follow-up, rollback flag and two independent reviewers. Supply hex signatures keyed by reviewer ID in `signatures`. Both reviewers sign the same bytes after agreement.

```python
unsigned = {k: v for k, v in row.items() if k != "signatures"}
message = b"serpweft-review-v1\n" + json.dumps(unsigned, ensure_ascii=True,
    sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
```

The gate holds until at least 10 projects, 100 distinct PRs, 1,000 paired labels, agreement, at least 99% critical recall and under 1% false alerts. A signature confirms that a configured key signed a record. An operator must independently check identity, deployment and label quality. The original pilot operation remains available for exploratory and simulated studies. No automatic publication.
