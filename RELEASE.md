## Resume interrupted crawls and select changes

For a single writer with run_id and SERPWEFT_CRAWL_DB, checkpoint_every saves the frontier every 1–500 page requests (default 50). Resume with the same job. `serpweft-ops crawl-diff comparison.json` accepts before and after crawl reports for one host. Only confirmed 404/410 responses count as missing. Review the ordered seeds before a new crawl.
