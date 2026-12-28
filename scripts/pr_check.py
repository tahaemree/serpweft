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
    parser.add_argument("--draft", nargs=3, metavar=("OWNER/REPO", "BASE_BRANCH", "HEAD_BRANCH"))
    parser.add_argument("--trusted-build", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    _check_path(args.public)

    def git(*flags):
        return subprocess.check_output(["git", *flags]).decode("utf8").rstrip("\n")

    old, new = [git("rev-parse", "--verify", "--end-of-options", ref+"^{commit}")
                for ref in (args.baseline, args.head)]
    if old == new:
        parser.error("Choose distinct revisions")
    files = git("diff", "--no-renames", "--name-only", "-z", old, new, "--").split("\0")
    changed = sorted(f for f in files if f)
    for path in changed:
        _check_path(path)
    options = {"sources": str(args.sources.resolve())} if args.sources else {}
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for sha in (old, new):
            folder = Path(tmp).resolve() / sha
            archive = folder.with_suffix(".zip")
            git("archive", "--format=zip", "--output="+str(archive), sha)
            with zipfile.ZipFile(archive) as stream:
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
    report["matched_sources"] = sorted({r["source"] for r in report["regressions"]
                                        if r.get("source") in changed})
    args.output.mkdir(mode=0o700)
    (args.output/"review.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    summary = render_summary(report)
    (args.output/"summary.md").write_text(summary, encoding="utf8")
    print(json.dumps(dict(commit=new, baseline=old, changed=len(changed), blocking=report["blocking"])))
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
