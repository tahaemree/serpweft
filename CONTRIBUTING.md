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
