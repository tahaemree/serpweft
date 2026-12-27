# Review profiles

Pass `--profile balanced --policy policy.json` to the verifier. The optional policy is a trusted local JSON file. Use a reviewed baseline policy in CI. Rules accept error, warn and off. Exceptions match candidate-relative file globs and run through the listed local date. Never use a blanket suppression for indexing.

```json
{"rules":{"long_title":"warn"},"exceptions":[{"code":"noindex","path":"preview/*.html","owner":"web","reason":"Private preview","expires":"2027-01-31"}]}
```

JSON lists suppressed findings separately. Only errors block. Invalid input always fails. A graph assumes a complete build. If index.html is absent, only incoming edge checks apply. SARIF reports exact parser lines for supported tags and line one for page-level findings.

## Deployment evidence

Use `--deployment evidence.json` for candidate observations. Map exact URL paths to any of status (integer), location (local destination), robots (X-Robots-Tag value), html (sanitized browser DOM string). Never include cookies, query strings or private HTML.

```json
{"/old/":{"status":301,"location":"/new/"},"/new/":{"status":200,"html":"<title>New</title>"}}
```

Optional `--redirects` accepts literal `/old/ /new/ 301` lines. `--headers` accepts a path glob followed by X-Robots-Tag lines. Files are never executed. Supply complete candidate data. Unknown status is counted separately and an existing static file can serve as redirect destination evidence. A missing observation never proves HTTP success. Redirect loops, temporary moves, mismatched render signals and blocked targets require review. Check only simple global robots.txt disallows here. This is not a full robots interpreter. Product image and offer checks are heuristics. Enable sitemap coverage only on a full export.
