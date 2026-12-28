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

class Repairs(unittest.TestCase):
    def test_move_duplicate_escalation(self):
        from gsc_workspace import repair_check
        for mode in ("move", "repeat", "raise"):
            d = example("repair-check")
            a, b = [d[k]["review"] for k in ("before","after")]
            warn = dict(a["regressions"][0], code="long_title", level="warning")
            a["regressions"].append(warn)
            b["regressions"] = [dict(warn)]
            if mode == "move":
                b["regressions"][0]["url"] = BASE+"other/"
            if mode == "repeat":
                b["regressions"].append(warn)
            if mode == "raise":
                b["regressions"][0]["level"] = "error"
                b["blocking"] = 1
            self.assertIn("new_regression", repair_check(d)["reasons"])

    def test_shared(self):
        from gsc_workspace import workspace
        d = example("repair-check")["after"]
        d["routes"].update(framework="next", routes=[], shared_templates={"../outside":dict(affected_urls=[])})
        with self.assertRaises(ValueError):
            workspace(d)

    def test_project_file(self):
        from gsc_server import _project_data
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder)/"duplicate.json"
            file.write_text('{"x":1,"x":2}')
            with patch.dict(os.environ, SERPWEFT_GRAPH=str(file)), self.assertRaises(ValueError):
                _project_data("SERPWEFT_GRAPH", {})

class Scope(unittest.TestCase):
    def test_provider(self):
        from gsc_live import provider_check, ENDPOINTS
        d = example("provider-check")
        r = d["responses"][0]
        d["responses"] = [dict(r, target=None), dict(r, result={"domain_rating":{"domain_rating":150}}),
            dict(r,provider="pagespeed",endpoint=ENDPOINTS["pagespeed"],result={"categories":{"seo":{"score":2}}})]
        self.assertEqual(provider_check(d)["blocking"], 3)

    def test_exclusive(self):
        from gsc_visibility import geo_track
        d = example("geo-track")
        for a, b in [("example.org", "sub.example.org"), ("sub.example.org","example.org")]:
            d["domain"],d["competitors"][0]["domain"] = a,b
            with self.assertRaises(ValueError):
                geo_track(d)

class Geo(unittest.TestCase):
    def test_month(self):
        from gsc_visibility import geo_track, geo_import
        p = example("geo-track")
        p["schedule"] = [dict(x,prompt_id=str(i)) for x in p["schedule"] for i in range(25)]
        p["dates"] = [f"2026-01-{i:02}" for i in range(1,31)]
        p["observations"] = [dict(x,date=day,citations=[],mentions=[],sentiment="neutral",cost_microusd=5)
                             for x in p["schedule"] for day in p["dates"]]
        report = geo_track(p)
        self.assertEqual((report["expected"],report["missing"]), (3000,0))
        self.assertEqual(sum(day["cost_microusd"] for day in report["daily"]),15000)
        d = example("geo-track")
        row = dict(d["observations"][0], date="2026-01-04")
        batch = dict(d,observations=[row])
        merged = geo_import(d,[batch,batch])
        self.assertEqual(geo_track(merged)["missing"], 7)
        with self.assertRaises(ValueError):
            geo_import(merged,[dict(batch,observations=[dict(row,mentions=["other"])])])
