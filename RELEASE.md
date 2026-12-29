## Join crawl evidence with mobile and desktop DOM changes

Run `serpweft-ops render-review examples/render-review.json`. Supply crawl output and authorized HTML and DOM pairs for each observed URL. Duplicates and mismatched HTML hashes are rejected. Missing coverage or sensitive differences exit 1. No external JavaScript runs. Keep captures private.
