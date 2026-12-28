"""Compare trusted, locally captured viewport pairs without network access."""

import base64
from pathlib import Path
import re
import sys


def compare(before, after, output):
    names = sorted(
        {
            p.name
            for folder in (before, after)
            for p in folder.glob("*.png")
            if re.fullmatch(r"[0-9]{3}-(desktop|mobile)-[0-9a-f]{12}\.png", p.name)
        }
    )
    if not 1 <= len(names) <= 40:
        raise ValueError("Expected 1-40 matched capture names")
    remaining = 50_000_000
    rows = []
    for name in names:
        pair = []
        for folder in (before, after):
            path = folder / name
            if path.is_symlink():
                raise ValueError("Unexpected symlink")
            if not path.exists():
                pair.append("<p>Missing capture</p>")
                continue
            with path.open("rb") as stream:
                data = stream.read(remaining + 1)
            remaining -= len(data)
            if remaining < 0 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("Invalid or excessive image data")
            pair.append(
                '<img alt="Viewport" src="data:image/png;base64,'
                + base64.b64encode(data).decode()
                + '">'
            )
        label = "identical bytes" if pair[0] == pair[1] else "review"
        rows.append(f"<h2>{name} · {label}</h2><section>{''.join(pair)}</section>")
    with output.open("x", encoding="utf8") as out:
        out.write(
            """<!doctype html><meta charset=utf-8><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'"><title>Viewport review</title><style>body{background:#12242c;color:white;font:16px system-ui;margin:4%}section{display:grid;grid-template-columns:1fr 1fr;gap:16px}img{width:100%}</style><h1>Before / After</h1>"""
            + "".join(rows)
        )


if __name__ == "__main__":
    compare(*map(Path, sys.argv[1:]))
