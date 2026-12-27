"""Prepare a private, reviewable release folder. No publishing or network calls."""

import hashlib
import json
from pathlib import Path
import tempfile

from gsc_dashboard import dashboard
from gsc_workspace import workspace, _check_page


def prepare(data, destination):
    from gsc_ops import review

    if destination.exists() or destination.is_symlink():
        raise ValueError("Choose an unused output folder")
    source = dict(data["workspace"])
    if "build" in data:
        if "review" in source:
            raise ValueError("Choose one review source")
        build = data["build"]
        if set(build) - {"before", "after", "base", "options", "entrypoints"}:
            raise ValueError("Unknown build option")
        _check_page(source["site_url"], build["base"])
        source["review"] = review(
            dict(build, commit=source["commit"], page=source["page"])
        )
    plan = workspace(source)
    details = dashboard({**data, "workspace": source})

    def encode(value):
        return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"

    impact = plan["change_impact"]
    blockers = len(plan["blockers"])
    checks = "\n".join("- " + s for s in plan["verification"]["checks"])
    rollback = "\n".join("- " + s for s in plan["rollback"]["steps"])
    summary = f"""# SerpWeft release review

Revision `{plan["commit"]}`

**{plan["risk"].upper()}** · {blockers} blockers · {len(plan["evidence_gaps"])} evidence gaps

Changed-file mapping covers {impact["affected_pages"]} pages. {len(impact["unmapped_files"])} changed files lack a route. Check private reports for traffic and scoped source details.

## Verification

{checks}

## Rollback

{rollback}

Human review required. This bundle never publishes a change.
"""
    payloads = {
        "workspace.json": encode(source),
        "plan.json": encode(plan),
        "review.md": summary,
        "report.html": details,
    }
    files = {k: hashlib.sha256(v.encode()).hexdigest() for k, v in payloads.items()}
    manifest = dict(
        schema="serpweft-release/1",
        commit=source["commit"],
        review_sha256=plan["verification"]["review_sha256"],
        files=files,
        blocking=blockers,
        auto_publish=False,
    )
    payloads["manifest.json"] = encode(manifest)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        folder = Path(staging) / "bundle"
        folder.mkdir(mode=0o700)
        for name, value in payloads.items():
            (folder / name).write_bytes(value.encode())
        if destination.exists() or destination.is_symlink():
            raise ValueError("Output exists")
        folder.rename(destination)
    return manifest


def verify(folder):
    path = Path(folder)
    expected = {"workspace.json", "plan.json", "report.html", "review.md"}
    if path.is_symlink() or {p.name for p in path.iterdir()} != expected | {
        "manifest.json"
    }:
        raise ValueError("Unexpected folder")
    if any(p.is_symlink() or not p.is_file() for p in path.iterdir()):
        raise ValueError("Unexpected artifact")
    manifest = json.loads((path / "manifest.json").read_bytes())
    if manifest["schema"] != "serpweft-release/1" or set(manifest["files"]) != expected:
        raise ValueError("Invalid manifest")
    for name in expected:
        if (
            hashlib.sha256((path / name).read_bytes()).hexdigest()
            != manifest["files"][name]
        ):
            raise ValueError("Changed artifact")
    plan = workspace(json.loads((path / "workspace.json").read_bytes()))
    if (
        plan != json.loads((path / "plan.json").read_bytes())
        or plan["commit"] != manifest["commit"]
        or plan["verification"]["review_sha256"] != manifest["review_sha256"]
        or len(plan["blockers"]) != manifest["blocking"]
        or manifest["auto_publish"] is not False
    ):
        raise ValueError("Inconsistent manifest")
    return dict(
        verified=True,
        commit=plan["commit"],
        blocking=manifest["blocking"],
        auto_publish=False,
    )
