"""Core tests intentionally require only the standard library."""
import json
from pathlib import Path
import tempfile
import unittest

from gsc_verify import scan, compare, impact

BASE = "https://example.org/"


class Offline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def build(self, **pages):
        for name, html in pages.items():
            (self.root / (name + ".html")).write_text(html, encoding="utf8")
        return scan(self.root, BASE)

    def test_metadata_tail(self):
        prefix = "a" * 240
        old = self.build(index=f"<title>{prefix}x</title>")
        new = self.build(index=f"<title>{prefix}y</title>")
        self.assertEqual(impact(old, new)["affected_pages"], 1)
        self.assertNotIn(prefix, json.dumps(compare(old, new)))

    def test_graph(self):
        self.build(index='<a href="a.html?q=x#f">ok</a><svg><a href="x"></a></svg>'
                   '<template><a href="b.html"></a></template>', a='<a href="lost/">', b="B")
        graph = {}
        pages = scan(self.root, BASE, graph=graph)
        self.assertEqual(graph[BASE + "a.html"]["sources"], [BASE])
        self.assertEqual(pages["a.html"]["broken_internal_link"], 1)
        self.assertEqual(pages["b.html"]["orphan_page"], 1)
        self.assertEqual(graph[BASE]["broken"], [])
        self.build(index='<a href="/missing"></a>')
        result = compare(pages, scan(self.root, BASE, graph={}))
        self.assertIn("broken_internal_link", {r["code"] for r in result["regressions"]})
