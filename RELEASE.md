SerpWeft is now an independent project with the original Git history and MIT attribution. It connects 30 read-only Search Console tools to Codex, Claude Code and other MCP clients.

## Try the release

```sh
uvx --from https://github.com/tahaemree/serpweft/releases/download/v3.1.0/serpweft-3.1.0-py3-none-any.whl serpweft doctor
```

The offline doctor reports missing configuration until you supply an account and exact property allowlist.

- Review matched net losses, quiet sites and missing high-traffic pages separately. Limit agent output after sorting with `return_limit`.
- Check previous changes on the same page, potential overlapping deployments and optional pre-deployment trends.
- Verify UTF-8 sitemap paths, duplicate metadata and traffic-weighted build impact locally. Export SARIF for CI.
- Keep existing OS vault profiles, environment variables and legacy CLI aliases. Restart your client after switching paths.

Download the wheel for Python, the .mcpb for Claude Desktop with uv, or the skills ZIP for a project. The compressed container works with `docker load -i serpweft-docker.tar.gz`. Compare files to SHA256SUMS before installation.

[English guide](https://github.com/tahaemree/serpweft/tree/v3.1.0) · [Türkçe rehber](https://github.com/tahaemree/serpweft/blob/v3.1.0/README.tr.md) · [Offline example](https://github.com/tahaemree/serpweft/blob/v3.1.0/examples/site-report.json)
