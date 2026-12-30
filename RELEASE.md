## Run one host-approved crawl from MCP

Default MCP tools remain read-only. To enable run_approved_crawl, pin SERPWEFT_CRAWL_JOB to a private absolute JSON file and SERPWEFT_CRAWL_SHA256 to its exact digest. Set SERPWEFT_CRAWL_REPORT to a new private absolute path. Each output path permits one attempt. Only a permitted root property and watch host can run up to 20 requests. Review results with diagnose_crawl.
