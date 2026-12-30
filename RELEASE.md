## Prepare an agent review bundle in one command

Run `serpweft autopilot . --allow-source index.html --base https://example.org --output ../review`. Optionally pass --edits containing a source-keyed map of sha256, before and after strings. Review candidate.json before using --candidate, --approve-sha256 and --trusted-check with a fresh output folder. Only successful rehearsals generate a PR draft. No automatic push, merge or deployment.
