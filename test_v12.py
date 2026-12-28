import json
import os
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import patch

from gsc_live import crawl

BASE = "https://example.org/"
SCOPE = dict(authorized=True, host="example.org", budget=10, seeds=[BASE])


def example(name):
    return json.loads(Path("examples", name + ".json").read_text(encoding="utf8"))


class Http(unittest.TestCase):
    def test_graph(self):
        def fetch(url):
            h = Message()
            h["Content-Type"] = "text/html"
            if url.endswith("robots.txt") or url.endswith("gone"):
                return 404, h, ""
            if url == BASE:
                h["X-Robots-Tag"] = "noindex"
                h["Link"] = '<https://example.org/>; rel="canonical"'
                return 200, h, "".join(f'<a href="/{x}">x</a>' for x in "abc")
            h["Location"] = {"a": "/b", "b": "/a", "c": "/gone"}[url[-1]]
            return 301, h, ""

        with patch.dict(os.environ, SERPWEFT_WATCH_HOSTS="example.org"), patch("time.sleep"), patch("gsc_live.request", fetch):
            report = crawl(SCOPE)
        page = report["pages"][BASE]
        self.assertIn("noindex", page["codes"])
        self.assertNotIn("canonical_absent", page["codes"])
        self.assertEqual(report["broken"], [(BASE, BASE+"c")])
        for name in "ab":
            self.assertEqual(report["pages"][BASE+name]["state"], "redirect_loop")
