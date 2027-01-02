# Local review dashboard

Run `serpweft-ops dashboard examples/dashboard.json --output report.html`. Open the new HTML locally. The example contains fictional data. Existing files are never overwritten. Do not upload private reports or attach them to public jobs.

The required `workspace` field is a workspace **input**. Optional sections each repeat the exact `client` and `site_url`. Use `trend.rows` for date and clicks in chronological order (latest 14), `keywords.rows` for query, previous/current position and competitor, `competition.rows` for competitor summaries, `visibility.rows` for dated AI and overall click counts and `graph.edges` for a verifier graph. Supply like-for-like periods and export only the intended property. Missing observations are left blank. The page shows the bounded task list and at most 500 edges. Use the underlying JSON to inspect omitted rows.

Filter any tab. Print includes all sections and hidden rows. No upload, telemetry or external dependencies. Treat the generated HTML and printed copies as private even when a filter hides a row.

## Project reports

Try tour/audit.html with fictional data or run `serpweft analyze --public dist --base https://example.org --output ../audit.html`. The priority bars filter the first table. Architecture shows click depth from the home page, followed links, unverified targets and relative internal weight. Select a depth or Unreached to inspect matching routes. Tables show 50 rows per page. Clear filters restores all rows. Printing includes every section and row, including paths and business counters. Never upload a private audit to the tour.

## Studio

Pass `{"language":"tr","projects":[{"intent":REPORT}]}` with each REPORT replaced by the JSON output of intent-audit. See [example](examples/studio.json). Run `serpweft-ops studio input.json --output review.html` with a new path. No server or network is required. Each project can include a crawl report as `crawl`, an authorized geo-track input as `geo` and up to 90 increasing daily `history` rows with date, clicks and conversions. Counts come from the supplied data only.

Use the page filter to restrict the list, then choose a pair for comparison. Matrix cells show percent overlap for up to ten URLs in that selection. A dash indicates no supplied pair. Mobile shows the ordered list. The timeline bars show clicks, select one for conversions. Print the selected view for a client after reviewing the underlying evidence. All projects are embedded in the file. Generate a separate file per client.
