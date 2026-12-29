## Rehearse approved source edits in a disposable checkout

See [the rehearsal guide](REHEARSE.md). A new local CLI verifies an approved candidate digest, source hashes, explicit scope and Git HEAD. It applies replacements only to a temporary copy, runs a separately chosen trusted check and discards the copy on either outcome. MCP stays read-only.
