import json
import os
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch


def example(name):
    return json.loads(Path("examples", name+".json").read_bytes())


class Crawl(unittest.TestCase):
    def test_chain_and_blocked_canonical(self):
        from gsc_live import crawl
        base = "https://example.org/"
        def fetch(url):
            h = Message()
            h["Content-Type"] = "text/html"
            key = url.split("/")[-1]
            if key == "robots.txt":
                return 200, h, "User-agent: *\nDisallow: /p\n"
            if key == "src":
                return 200, h, '<link rel="canonical" href="/p"><a href="/p">P</a><a href="/a">A</a>'
            h["Location"] = {"a":"/b","b":"/c","c":"/b"}[key]
            return 301, h, ""
        with patch.dict(os.environ, SERPWEFT_WATCH_HOSTS="example.org"), patch("gsc_live.request",fetch), patch("time.sleep"):
            result = crawl(dict(authorized=True,host="example.org",seeds=[base+"src"],budget=15,depth=5))
        self.assertIn((base+"src",base+"a"), result["failed_links"])
        self.assertIn("canonical_target_unverified",result["pages"][base+"src"]["codes"])
