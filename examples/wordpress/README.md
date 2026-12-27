# WordPress snapshot

Export public rendered HTML from two revisions with the same permalink settings. Omit admin, account, preview and private pages. Keep each complete snapshot local. Map /about/ to about/index.html. No WordPress credentials are needed.

```sh
serpweft-verify --before old --after new --base https://example.org/ --graph candidate.json
```

Exit 0 means no new findings, 1 means review regressions, 2 means invalid input. A partial export may misclassify valid links. Keep the graph private and use a new output path for every run.
