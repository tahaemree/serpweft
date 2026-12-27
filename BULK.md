# Large exports

For Search Analytics, `serpweft weights --coverage --requests 4` allows four 25,000-row page reads in addition to freshness checks. Range 1–20. A full final batch signals possible truncation. The API can omit rows even below the limit.

For an existing [Search Console BigQuery export](https://support.google.com/webmasters/answer/12917991?hl=en), check ExportLog for all days and use the following read-only query in a trusted project. Set the table identifier and typed DATE and STRING parameters, check estimated cost and set maximum bytes billed before running. SerpWeft does not submit jobs.

```sql
SELECT url, SUM(clicks) AS clicks
FROM `project.searchconsole.searchdata_url_impression`
WHERE data_date BETWEEN DATE_SUB(@through, INTERVAL 27 DAY) AND @through
  AND site_url = @property AND LOWER(search_type) = 'web'
GROUP BY url
```

Save all rows with header url,clicks. Keep the CSV private. Use `serpweft-ops bulk bulk.json` and redirect UTF-8 stdout to a new private weights file. Repeated rows accumulate. Memory scales with the route inventory and matched pages. Use capped false only after verifying completeness. The end date is a user assertion.

```json
{"csv":"organic.csv","through":"2026-01-28","pages":{"https://example.org/":"index.html"}}
```
