"""Run from the repository root. No network calls, commits, tags or pushes."""

import argparse
import json
from pathlib import Path
import re
import tomllib


def bump(version, part):
    numbers = list(map(int, version.split(".")))
    index = ("major", "minor", "patch").index(part)
    numbers[index] += 1
    numbers[index + 1:] = [0] * (2 - index)
    return ".".join(map(str, numbers))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=("major", "minor", "patch", "check"))
    parser.add_argument("--notes", type=Path)
    args = parser.parse_args()
    project = Path("pyproject.toml")
    lock = Path("uv.lock")
    plugins = [Path(p) for p in (
        "manifest.json", ".claude-plugin/plugin.json", ".cursor-plugin/plugin.json"
    )]
    docs = [Path("README.md"), Path("README.tr.md")]
    release, history = Path("RELEASE.md"), Path("CHANGELOG.md")
    files = {p: p.read_text(encoding="utf8") for p in
             [Path("gsc_release.py"), project, lock, *plugins, *docs, Path("server.json"), release, history]}
    old = tomllib.loads(files[project])["project"]["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", old):
        parser.error("Expected a stable project version")
    marker = f'name = "serpweft"\nversion = "{old}"'
    for path in (project, lock):
        if files[path].count(marker) != 1:
            parser.error(f"Unexpected package version in {path}")
    registry = json.loads(files[Path("server.json")])
    if (registry["version"] != old or registry["packages"][0]["identifier"] !=
            f"ghcr.io/tahaemree/serpweft:v{old}"):
        parser.error("Unexpected registry version")
    for path in plugins:
        if json.loads(files[path])["version"] != old or files[path].count(f'"{old}"') != 1:
            parser.error(f"Unexpected plugin version in {path}")
    for path in docs:
        if f"/releases/tag/v{old}" not in files[path]:
            parser.error(f"Missing release link in {path}")
    if not files[history].startswith(f"# SerpWeft {old}\n"):
        parser.error("Unexpected changelog heading")
    if args.part == "check":
        print(old)
        return
    if not args.notes or not (notes := args.notes.read_text(encoding="utf8").strip()):
        parser.error("Supply a nonempty Markdown file with --notes")
    new = bump(old, args.part)
    module=Path("gsc_release.py")
    files[module]=files[module].replace(f'PRODUCER = "{old}"', f'PRODUCER = "{new}"')
    for path in (project, lock):
        files[path] = files[path].replace(marker, marker.replace(old, new))
    for path in plugins:
        files[path] = files[path].replace(f'"{old}"', f'"{new}"')
    for path in [*docs, Path("server.json")]:
        files[path] = re.sub(r"(?<!### v)(?<![0-9.])" + re.escape(old) + r"(?![0-9])", new, files[path])
    files[release] = notes + "\n"
    files[history] = f"# SerpWeft {new}\n\n{notes}\n\n" + files[history]
    for path, content in files.items():
        path.write_text(content, encoding="utf8", newline="\n")
    print(f"Prepared {old} -> {new}. Review git diff before committing.")


if __name__ == "__main__":
    main()
