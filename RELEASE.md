## Trace failed redirects and report uncertain canonicals

Crawl now reports links entering a loop and labels missing or inaccessible canonical targets canonical_target_unverified. A robots exclusion cannot prove non-indexability. Checkpointed scans quarantine HTTP 429 after three attempts and retain host cooldowns. Followed URLs get priority at the 2,000-link cap.
