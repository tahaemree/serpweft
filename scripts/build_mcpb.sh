#!/usr/bin/env bash
# Build dist/serpweft-<version>.mcpb for one-click Claude Desktop install.
#
# Files are copied into a staging dir from an explicit list, so nothing else in the
# checkout (.env, tokens, client secrets, tests, local notes) can end up in the bundle.
set -euo pipefail

cd "$(dirname "$0")/.."

version=$(sed -n 's/^version = "\(.*\)"$/\1/p' pyproject.toml | head -1)
manifest_version=$(node -p "require('./manifest.json').version")
if [[ "$version" != "$manifest_version" ]]; then
  echo "manifest.json version ($manifest_version) does not match pyproject.toml ($version)" >&2
  exit 1
fi

stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT

cp manifest.json pyproject.toml uv.lock gsc_server.py gsc_auth.py gsc_page.py gsc_verify.py gsc_opportunities.py gsc_deployment.py gsc_ops.py gsc_capture.py gsc_value.py gsc_study.py gsc_portfolio.py gsc_frameworks.py gsc_performance.py gsc_competition.py gsc_visibility.py gsc_live.py gsc_dashboard.py gsc_release.py gsc_workspace.py gsc_experiments.py gsc_evidence.py gsc_browser.py README.md LICENSE "$stage/"
cp assets/logo.png "$stage/icon.png"
cp README.tr.md SECURITY.md "$stage/"

mkdir -p dist
out="dist/serpweft-$version.mcpb"
mcpb validate "$stage/manifest.json"
mcpb pack "$stage" "$out"
echo "built $out"
