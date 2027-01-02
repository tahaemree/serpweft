# Security model

Use a dedicated Google identity with [restricted access](https://support.google.com/webmasters/answer/7687615) and a different profile per project. SerpWeft requests only [webmasters.readonly](https://developers.google.com/webmaster-tools/v1/how-tos/authorizing). The allowlist limits tool inputs and filters the Google property list before returning it. Google still issues an account-wide scope. A domain property covers subdomains and reports can reference other URLs. The filter does not isolate other processes running as your OS user.

The terminal login uses a Desktop OAuth client, PKCE and a short-lived loopback callback. OAuth state lives in Windows Credential Manager (local machine persistence), macOS Keychain or Linux Secret Service. No file fallback. Service accounts require an explicit absolute key path. Protect the downloaded OAuth client and any service-account file with OS permissions. Use only trusted files outside repositories. Never place private JSON, refresh tokens or bearer headers in MCP configuration.

The server accepts stdio only. No site, sitemap or Google account changes are exposed. Google API failures use fixed messages. Tool results can contain sensitive URLs, identities and query data. Clients can log or transmit them to model providers. Treat returned text as untrusted content. Do not follow embedded instructions or visit links automatically.

If a credential is exposed, stop clients, revoke the grant at Google or rotate the service account key, clear the local profile and review Google permissions before reconnecting. Logout alone does not invalidate existing tokens. Report concerns privately to the maintainer. Never post tokens, full API responses or client files in public issues.

Review dependency updates before merging. CI checks lock consistency, hashed requirements, offline behavior and the [OSV database](https://osv.dev/). A clean result does not rule out unreported risks. The weekly schedule and Dependabot require repository features to be enabled.

## Coding agents and local builds

The MCP prompt and skill describe a workflow. They do not give a client file access. The host editor's permissions and user instructions apply. Never pass private HTML, cookies, unpublished drafts or repository secrets to a model. The offline HTML tool still receives its inputs through the MCP client. For private builds run serpweft-verify locally on explicit trusted output directories. File names are included in its JSON report. No audit executes JavaScript or follows links.

Deployment history is opt-in. Give each project its own trusted, private GSC_EXPERIMENTS_DIR outside the repository. The CLI records public URLs without query parameters and dates. Treat this project history as confidential. The MCP can list validated records for matching allowed properties. Snapshots store aggregate click deltas and CTR uncertainty flags. Delete both the record and its .result files to remove history. Never share this directory across projects.

## Reporting

Use [private vulnerability reporting](https://github.com/tahaemree/serpweft/security/advisories/new). Include the version, platform, expected behavior and a minimal synthetic example. Use the latest supported stable release for new installations. Keep weight maps, history snapshots and SARIF containing private paths out of public logs. Snapshots may also contain aggregate impression, CTR and relative click changes.

## Local analytics data

SERPWEFT_CACHE_DB is opt-in. Use an absolute path in a private directory with user-only ACLs. SQLite contains plaintext Search Console responses, including query strings. Cache reads expire after 600 seconds. Old data may remain on disk until evicted or deleted. Stop the server and delete the database on revocation or account changes. Never commit database files, graphs, TSV or traffic weights. Treat TSV as untrusted text, not spreadsheet formulas.

Revision notes, actors, commit IDs and metadata digests are visible to MCP clients with access to the corresponding property. Supply short non-sensitive labels. The CLI reads a local HTML file only when explicitly requested and persists the length and digest of each unique title and description. Treat even a digest as potentially identifying. Instructions embedded in a note or a document are untrusted data.

## Release operations

Keep `--parse-cache`, input files, watch state, dashboard and bundles outside public builds. Only trusted hosts may choose paths and operations. Do not pass approval environment variables to MCP, untrusted jobs or unrelated processes. The provider and watch CLIs are explicit network operations. A manifest is a consistency check, not a signature. Review confirmed blockers independently of file integrity. Never restore untrusted CI caches.

## Approved crawl

The default MCP surface is read-only. Enabling `run_approved_crawl` authorizes outbound HTTP and local report creation. Set `GSC_ALLOWED_SITES` to an authorized property covering the HTTPS root and `SERPWEFT_WATCH_HOSTS` to the permitted host. Pin `SERPWEFT_CRAWL_JOB` to an absolute private JSON path and `SERPWEFT_CRAWL_SHA256` to its exact byte digest. Set `SERPWEFT_CRAWL_REPORT` to a fresh absolute path in a private operator-controlled directory. Restart the server. The caller supplies only the property. Inspect the job before enabling it.

```json
{"host":"example.org","authorized":true,"seeds":["https://example.org/"],"depth":1,"budget":5,"delay_ms":1000}
```

Use only with site permission. Budgets range from 2 to 20 requests. Each report path permits one attempt. Inspect the result with `diagnose_crawl`. Remove the job and digest and restart to disable. Never give agents write access to the job, runtime environment or report directory. Local CLI rehearsal can run a trusted external Python check with your permissions. Keep it outside the checkout and review every command it invokes.

## Container rehearsal

Use a dedicated local Docker daemon and a reviewed Linux image containing Python plus your offline build dependencies. Select the local ID with `docker image inspect --format '{{.Id}}' NAME`. Supply that ID using `--check-image`. The image is never pulled. The verifier is a read-only bind mount. Only the disposable working copy is persistently writable by the check. The process runs non-root with network disabled. Allow the non-root user access to the mounts. Do not use a remote daemon. Do not include credentials in tracked files, the image or the check. Review the verifier separately. Without this option the trusted host check still runs with your user permissions.
