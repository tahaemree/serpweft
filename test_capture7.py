import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
from gsc_verify import scan, compare
from gsc_deployment import check


def check_page(raw, dom, headers="", robots=""):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"index.html").write_text(raw)
        (root/"robots.txt").write_text(robots)
        pages=scan(root,"https://example.org/")
        args=SimpleNamespace(before=root,after=root,deployment=root/"d.json",headers=root/"_headers",redirects=None)
        args.headers.write_text(headers)
        args.deployment.write_text(json.dumps({"/":{"status":200,"html":dom}}))
        changes=compare(pages,pages)
        check(args,changes,pages,pages)
        return {i["code"] for i in changes["regressions"]}


class Capture(unittest.TestCase):
    def test_headers(self):
        page='<title>Example</title>'
        self.assertIn("header_canonical_conflict",check_page(page,page,'/\n Link: </else>; rel="canonical"'))
        self.assertNotIn("header_canonical_conflict",check_page(page,page,'/\n Link: </>; rel=canonical'))
        self.assertIn("robots_blocks_noindex",check_page(page,page,'/\n X-Robots-Tag: noindex','User-agent: *\nDisallow: /'))
