# From route to source

```json
{"framework":"next","files":["app/news/page.tsx"],"pages":{"https://example.org/news":"news.html"},"manifest":{}}
```

Use repository-relative paths from tracked files. Capture stdout as UTF-8 JSON. Set the server environment variable SERPWEFT_ROUTES to this file. Extract its sources object into a separate JSON file for verifier --sources. Rebuild per commit. Mappings are review hints, never authority to edit.

Next app and pages, Nuxt pages and Astro src/pages use conventional static filenames. Check candidates against the build. Explicit full URL to tracked file entries in manifest take priority. For React router, Laravel views, WordPress templates and Flutter web supply those entries from your router or build instrumentation. These frameworks use the same explicit adapter. Include each locale and concrete dynamic path. Never run repository code to infer a mapping here. Missing or ambiguous conventions stay unknown. Sibling counts cover mapped routes only.

### Internal discovery

`serpweft-ops network input.json` takes `site_url`, `start`, optional `target`, the `graph` object from `--graph` and optional `rows` containing `{"keys":["query","https://example.org/"],"impressions":40}` and `competitor_queries` strings. It uses shortest followed paths. A nofollow-only page is a review hint. Query values in links are counted but not exported. Suggestions require two overlapping queries. A potential gap means absent from supplied rows, not evidence of a missing page. Match device, language, country and dates before comparing.
