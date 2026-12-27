## Reuse verified page parses between builds

Use --parse-cache /private/site.json outside both snapshots. Reuse is keyed by parser revision, normalized URL and content digest. Site-wide checks still run. See VALIDATION.md for cold and warm parity measurements.
