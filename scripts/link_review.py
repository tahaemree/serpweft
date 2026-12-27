"""Compare internal anchor destinations and incoming page counts offline."""
import argparse
import json
from pathlib import Path
import sys
from urllib.parse import unquote, urljoin, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gsc_page import _Page
from gsc_verify import normalize_url, scan


class Anchors(_Page):
    def __init__(self):
        super().__init__()
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if not self.ignored:
            for key, value in attrs:
                if value and (key == "id" or tag == "a" and key == "name"):
                    self.ids.add(value)


def snapshot(root, base, style, fragments):
    graph = {}
    pages = scan(root, base, style, graph=graph)
    incoming = {url: len(node["sources"]) for url, node in graph.items()}
    if not fragments:
        return incoming, set()
    ids = {}
    links = set()
    for name, page in pages.items():
        url = page["_meta"]["url"]
        parser = Anchors()
        parser.feed((root / name).read_text(encoding="utf-8-sig"))
        parser.close()
        ids[url] = parser.ids
        for href in parser.links:
            dest = urlsplit(urljoin(urljoin(url, parser.base or ""), href))
            target = normalize_url(dest._replace(fragment="", query="").geturl())
            anchor = unquote(dest.fragment.partition(":~:")[0])
            if target in incoming and anchor and anchor.lower() != "top":
                links.add((name, target, anchor))
    return incoming, {link for link in links if link[2] not in ids[link[1]]}


def compare_links(before, after, base, style="file", fragments=False, minimum=None):
    old, previous = snapshot(before, base, style, fragments)
    new, current = snapshot(after, base, style, fragments)
    limits = {} if minimum is None else minimum
    if not isinstance(limits, dict) or any(
        not url.startswith(base) or type(n) is not int or n < 1 for url, n in limits.items()
    ):
        raise ValueError
    losses = {url: [old[url], new[url]] for url in sorted(old.keys() & new.keys()) if old[url] > new[url]}
    below = sorted(url for url, n in limits.items() if new.get(url, 0) < n)
    return dict(lost_inlinks=losses, below_minimum=below, new_missing_fragments=sorted(current-previous))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--before", type=Path, required=True)
    cli.add_argument("--after", type=Path, required=True)
    cli.add_argument("--base", required=True)
    cli.add_argument("--url-style", choices=("file", "strip-html", "directory"), default="file")
    cli.add_argument("--fragments", action="store_true")
    cli.add_argument("--minimum", type=Path)
    args = cli.parse_args()
    try:
        base = urlsplit(args.base)
        if (base.scheme not in ("https","http") or not base.hostname or base.username is not None
                or base.query or base.fragment or not args.base.endswith("/") or args.before.samefile(args.after)):
            raise ValueError
        limits = json.loads(args.minimum.read_text(encoding="utf-8-sig")) if args.minimum else {}
        if not isinstance(limits, dict):
            raise ValueError
        result = compare_links(args.before, args.after, args.base, args.url_style, args.fragments, limits)
    except (OSError, ValueError, TypeError, RecursionError):
        cli.error("Check the builds, public base URL and minimum incoming page counts.")
    print(json.dumps(result))
    return int(bool(result["new_missing_fragments"] or result["below_minimum"]))


if __name__ == "__main__":
    sys.exit(main())
