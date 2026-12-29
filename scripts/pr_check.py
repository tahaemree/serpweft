"""Review two exact Git snapshots. Builds and remote drafts are explicit opt-ins."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gsc_ops import review
from gsc_workspace import _check_path
from review import render_summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--base", required=True)
    parser.add_argument("--page", required=True)
    parser.add_argument("--public", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--workspace", type=Path, help="Host-provided workspace without review")
    parser.add_argument("--deployment", type=Path, help="Status and rendered HTML by route")
    parser.add_argument("--prior", type=Path, help="Pre-repair workspace from a previous run")
    parser.add_argument("--allow-source", action="append")
    parser.add_argument("--draft", nargs=3, metavar=("OWNER/REPO", "BASE_BRANCH", "HEAD_BRANCH"))
    parser.add_argument("--trusted-build", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.trusted_build is not None and (not args.trusted_build or any(
            arg.split("=")[0] in parser._option_string_actions for arg in args.trusted_build)):
        parser.error("Specify PR options before --trusted-build")
    _check_path(args.public)
    if args.prior and not (args.workspace and args.allow_source and args.deployment):
        parser.error("A repair needs workspace, deployment and allowed source paths")
    if args.draft and not args.prior:
        parser.error("Draft creation requires verified repair evidence")

    def git(*flags):
        return subprocess.check_output(["git", "--no-replace-objects", *flags]).decode("utf8").rstrip("\n")

    old, new = [git("rev-parse", "--verify", "--end-of-options", ref+"^{commit}")
                for ref in (args.baseline, args.head)]
    if old == new:
        parser.error("Choose distinct revisions")
    files = git("diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", old, new, "--").split("\0")
    changed = sorted(f for f in files if f)
    for path in changed:
        _check_path(path)
    options = {"sources": str(args.sources.resolve())} if args.sources else {}
    if args.deployment:
        options["deployment"] = str(args.deployment.resolve())
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for sha in (old, new):
            folder = Path(tmp).resolve() / sha
            archive = folder.with_suffix(".zip")
            git("archive", "--format=zip", "--output="+str(archive), sha)
            with zipfile.ZipFile(archive) as stream:
                tracked = set(git("ls-tree", "-rz", "--name-only", sha).split(chr(0))) - {""}
                if tracked != {e.filename for e in stream.infolist() if not e.is_dir()}:
                    parser.error("Incomplete Git snapshot, check export-ignore and submodules")
                for entry in stream.infolist():
                    _check_path(entry.filename.rstrip("/"))
                    if entry.external_attr >> 28 == 10:
                        parser.error("Use a snapshot without symlinks")
                stream.extractall(folder)
            if args.trusted_build:
                subprocess.run(args.trusted_build, cwd=folder, check=True, timeout=900)
            paths.append(str(folder / args.public))
        report = review(dict(before=paths[0], after=paths[1], base=args.base, page=args.page,
                             commit=new, options=options))
    report["baseline"] = old
    report["changed_files"] = changed
    report["cumulative_changed_files"] = changed
    report["matched_sources"] = sorted({r["source"] for r in report["regressions"]
                                        if r.get("source") in changed})
    args.output.mkdir(mode=0o700)
    (args.output/"review.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    summary = render_summary(report)
    (args.output/"summary.md").write_text(summary, encoding="utf8")
    print(json.dumps(dict(commit=new, baseline=old, changed=len(changed), blocking=report["blocking"])))
    if args.workspace:
        from gsc_release import handoff, strict_json
        from gsc_workspace import workspace
        source = strict_json(args.workspace.read_bytes())
        if source["commit"] != new or source["page"] != args.page or "review" in source:
            parser.error("Expected matching fresh workspace inputs")
        source["review"] = report
        source["changed_files"] = changed
        workspace(source)
        (args.output/"workspace.json").write_text(json.dumps(source, indent=2), encoding="utf8")
        if args.prior:
            result = handoff(dict(before=strict_json(args.prior.read_bytes()), after=source, baseline=old),
                             args.allow_source, args.output/"handoff")
            print(json.dumps(dict(next_step=result["next_step"], repair_files=len(result["changed_files"]), reasons=result["reasons"])))
            if result["blocking"]:
                return 1
    if report["blocking"]:
        return 1
    if args.draft:
        repo, base, head = args.draft
        for branch, sha in ((base, old), (head, new)):
            remote = subprocess.check_output(["gh","api",f"repos/{repo}/git/ref/heads/{branch}","--jq",".object.sha"], text=True)
            if remote.strip() != sha:
                parser.error("Remote revision changed")
        subprocess.run(["gh","pr","create","--draft","--repo",repo,"--base",base,"--head",head,
                        "--title","SEO review "+new[:12],"--body-file",str(args.output/"summary.md")], check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
