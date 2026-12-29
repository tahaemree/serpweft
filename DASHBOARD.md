# Local review dashboard

Run `serpweft-ops dashboard examples/dashboard.json --output report.html`. Open the new HTML locally. The example contains fictional data. Existing files are never overwritten. Do not upload private reports or attach them to public jobs.

The required `workspace` field is a workspace **input**. Optional sections each repeat the exact `client` and `site_url`. Use `trend.rows` for date and clicks in chronological order (latest 14), `keywords.rows` for query, previous/current position and competitor, `competition.rows` for competitor summaries, `visibility.rows` for dated AI and overall click counts and `graph.edges` for a verifier graph. Supply like-for-like periods and export only the intended property. Missing observations are left blank. The page shows the bounded task list and at most 500 edges. Use the underlying JSON to inspect omitted rows.

Filter any tab. Print includes all sections and hidden rows. No upload, telemetry or external dependencies. Treat the generated HTML and printed copies as private even when a filter hides a row.

## Project reports

Try tour/audit.html with fictional data or run `serpweft analyze --public dist --base https://example.org --output ../audit.html`. The priority bars filter the first table. Architecture shows click depth from the home page, followed links, unverified targets and relative internal weight. Select a depth or Unreached to inspect matching routes. Tables show 50 rows per page. Clear filters restores all rows. Printing includes every section and row, including paths and business counters. Never upload a private audit to the tour.
