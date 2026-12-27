# Review profiles

Pass `--profile balanced --policy policy.json` to the verifier. The optional policy is a trusted local JSON file. Use a reviewed baseline policy in CI. Rules accept error, warn and off. Exceptions match candidate-relative file globs and run through the listed local date. Never use a blanket suppression for indexing.

```json
{"rules":{"long_title":"warn"},"exceptions":[{"code":"noindex","path":"preview/*.html","owner":"web","reason":"Private preview","expires":"2027-01-31"}]}
```

JSON lists suppressed findings separately. Only errors block. Invalid input always fails. A graph assumes a complete build. If index.html is absent, only incoming edge checks apply. SARIF reports exact parser lines for supported tags and line one for page-level findings.
