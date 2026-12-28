import unittest
from datetime import datetime, timezone
from gsc_deployment import deadlines, header_links
from gsc_page import inspect_markup

class Parity(unittest.TestCase):
    def test_deadlines(self):
        now = datetime(2025,1,1,tzinfo=timezone.utc)
        for scope in ("","googlebot: ","*: ","bingbot: "):
            for date,expected in (("2025-01-01",["unavailable_after_expired"]),("Fri, 01 Jan 2100 00:00:00 GMT",[]),("broken",["unavailable_after_invalid"])):
                with self.subTest(scope=scope,date=date):
                    self.assertEqual(list(deadlines(scope+"noindex, unavailable_after: "+date+", max-snippet:-1",now)), [] if scope.startswith("bing") else expected)

    def test_links(self):
        meta = {"url":"https://example.org/","alternates":{}}
        self.assertEqual(header_links('</>; rel=canonical, </x>; rel=canonical',meta,{}),{"header_canonical_conflict"})

    def test_head(self):
        report,_=inspect_markup("https://example.org/","<body><title>B</title><meta name=robots content=noindex><link rel=alternate hreflang=en href=/>")
        self.assertTrue({"title_outside_head","robots_outside_head","hreflang_outside_head","noindex"} <= {x["code"] for x in report["findings"]})
