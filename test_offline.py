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
