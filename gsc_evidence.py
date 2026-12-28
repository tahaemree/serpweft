"""Bounded local evidence. MCP consumers never open caller-supplied paths."""
import hashlib
import json
from collections import Counter
from pathlib import Path

from gsc_page import inspect_markup, normalize_url


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def read_html(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular local file")
    with path.open("rb") as file:
        raw = file.read(8_000_001)
    if not raw.strip() or len(raw) > 8_000_000:
        raise ValueError("Expected 1 to 8000000 bytes")
    return raw


def page_summary(data):
    raw = read_html(data["path"])
    url = normalize_url(data["page_url"])
    report, _ = inspect_markup(url, raw.decode("utf-8-sig"))
    summary = dict(schema="page/1", page_url=url, sha256=hashlib.sha256(raw).hexdigest(),
                   counts=report["counts"],
                   codes=dict(Counter(x["code"] for x in report["findings"])))
    return dict(summary=summary, summary_sha256=digest(summary))


def unpack(summary, expected, url):
    import re
    if (not isinstance(summary, dict) or set(summary) != {"schema","page_url","sha256","counts","codes"}
            or summary["schema"] != "page/1" or summary["page_url"] != normalize_url(url)
            or not re.fullmatch("[0-9a-f]{64}", summary["sha256"])
            or len(json.dumps(summary)) > 16384 or digest(summary) != expected):
        raise ValueError("Invalid summary")
    for group in (summary["counts"], summary["codes"]):
        if not isinstance(group, dict) or any(
            not re.fullmatch("[a-z0-9_]{1,80}", k) or type(v) is not int or not 0 <= v <= 8000000
            for k, v in group.items()
        ):
            raise ValueError("Invalid counts")
    return dict(counts=summary["counts"], sha256=summary["sha256"],
                findings=[dict(code=k, occurrences=v) for k,v in sorted(summary["codes"].items())],
                scope="Supplied summary. Verify its digest independently before use.")
