# Optional Analytics context

```json
{"origin":"https://example.org","start":"2026-01-01","end":"2026-01-28","rows":[["/news",120,5]]}
```

For offline reports ask your authorized Analytics MCP or export for a single host and Organic Search sessions. Supply [landingPage, sessions, keyEvents] rows without query strings. Keep dates and time zone aligned when comparing with Search Console. Key events can exceed sessions. Missing rows stay unknown.

For live CLI use enable the Data API, grant a dedicated service account Viewer on one property and set SERPWEFT_GA_PROPERTY to its numeric ID and SERPWEFT_GA_KEY to the private key file path outside your checkout. Omit rows. Run `serpweft-ops analytics-live ga.json`. The single report caps at 25,000 rows. Check coverage before interpretation. Never place keys on a PR runner. The MCP only consumes your saved private report.

[Report API](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/properties/runReport) · [Fields](https://developers.google.com/analytics/devguides/reporting/data/v1/api-schema)
