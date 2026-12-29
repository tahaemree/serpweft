# Rehearse a change before opening a PR

Use only reviewed code on an isolated runner without credentials. A temporary directory protects the original checkout from normal candidate writes. It does not isolate processes, environment variables or network access. Never run an untrusted check or allow a model to approve its own proposal.

1. Start at a clean Git repository root. Save a fresh `fix --review` plan outside the project. Only regular tracked files are copied. Untracked dependencies and build artifacts are excluded.
2. Prepare a UTF-8 JSON object mapping each approved path to the complete replacement text. Review the exact bytes and obtain the SHA-256 independently, for example with `sha256sum ../changes.json`.
3. Provide a trusted external Python verifier. Its working directory is the temporary project. Run your trusted build, tests and local device checks there, exiting nonzero for failed or missing evidence. The verifier runs with the current interpreter and a ten minute deadline. Output is suppressed. Put private logs outside the copy as needed.

```sh
serpweft rehearse ../before.json ../changes.json --allow-source app/page.tsx --approve-sha256 "$REVIEWED_DIGEST" --trusted-check ../ci/verify.py
```

The copy is discarded on completion. The JSON receipt identifies the original HEAD and reviewed file hashes. Have the editor apply those bytes on a review branch, then rebuild, compare the baseline plan, and run `serpweft handoff` with independent device evidence. A successful check alone cannot authorize a merge. No repository hook, command or verifier path is selected by candidate JSON.
