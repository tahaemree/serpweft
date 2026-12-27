# Contributing to SerpWeft

Use Python 3.11+ and uv. Branch from main and keep each PR focused on one observable behavior.

```sh
uv sync --locked --no-dev --no-editable
uv run --no-sync python -m unittest -q
uv run --no-sync python scripts/e2e_check.py
uv run --no-sync python scripts/demo.py
```

Reinstall with `--reinstall-package serpweft` after source changes for installed-package checks. Include a regression fixture, expected API cost and a brief user-facing example. Update both guides when behavior changes. If demo output changes, regenerate examples/site-report.json as UTF-8. Use fictional inputs only.

Use @property_tool for property-scoped requests. Reject unknown properties before authentication. Keep login and local writes outside MCP. Preserve missing values and test small properties, truncated windows and quota errors. See [security reporting](SECURITY.md).

## Maintainers

Run the checks above and review dependency changes. Update pyproject.toml, MCPB, both plugin manifests, uv.lock, RELEASE.md and installation links. Tag a tested main commit as vX.Y.Z. The Release workflow rebuilds the distributions, tests the wheel and container and publishes the release with checksums. For PyPI configure a trusted publisher for tahaemree/serpweft, pypi.yml and environment pypi. Dispatch that workflow on the published tag. Never commit a token.

## Pull requests and releases

Use a branch and resolve all review conversations. The required **SerpWeft quality** check combines the platform matrix, Docker and Action smoke tests, locked dependency audit and clean wheel installation. Rebase or merge current main before merging. Do not bypass a failing audit. After a dependency update run `uv export --locked --no-dev --no-emit-project --no-header -o requirements.txt` and commit the regenerated export. MCP major upgrades require a separate compatibility review.

From a clean release branch run `python scripts/prepare_release.py patch --notes ../notes.md` with a reviewed Markdown release body. Use `minor` or `major` for larger releases. The script updates the project, lock entry, plugin manifests, both guides, release notes and changelog. Inspect `git diff`, run `python scripts/prepare_release.py check` and `uv lock --check`, then open a PR. Only after merge, tag the verified main commit with `v` plus the checked version and push that tag to start the release workflow. The script never publishes. The standalone Action has its own version cycle.
