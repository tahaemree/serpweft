import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


def example(name):
    return json.loads(Path("examples", name+".json").read_bytes())


class Repair(unittest.TestCase):
    def test_replacement(self):
        from gsc_workspace import repair_check
        d = example("repair-check")
        row = d["before"]["review"]["regressions"][0]
        for name, links in (("before", ["/a", "/b"]), ("after", ["/c"])):
            review = d[name]["review"]
            review["regressions"] = [dict(row, level="warning", code="broken_internal_link", target=u) for u in links]
            review["blocking"] = 0
        check = repair_check(d)
        self.assertIn("new_regression", check["reasons"])
        self.assertEqual(len(check["introduced"]), 1)
        self.assertEqual(check["next_step"], "stop")

    def test_missing(self):
        from gsc_workspace import review_tasks
        args = SimpleNamespace(root=Path.cwd(), sources=None, allow_source=[])
        plan = review_tasks(args, dict(pages=[], skipped=1))
        self.assertEqual(plan["next_step"], "review_scope")

class Providers(unittest.TestCase):
    def test_semantics(self):
        from gsc_competition import competition, import_reports
        from gsc_live import ENDPOINTS
        for tag in ("nofollow", "ugc", "sponsored", True, "1"):
            row = dict(Domain="blog.test", Target="rival.org", Nofollow=tag)
            export = dict(provider="semrush", source="source", as_of="2026-01-01", locale="en-US",
                          device="desktop", authorized=True, backlinks=[row])
            self.assertFalse(competition(dict(own_domain="example.org", exports=[export]))["findings"][0]["dofollow"])
        response = dict(provider="semrush", endpoint=ENDPOINTS["semrush"], database="us", device=None,
                        target="other.org", fetched_at="2026-01-01T12:00Z", result=[])
        with self.assertRaises(ValueError):
            import_reports(dict(reports=[dict(device="mobile", response=response, authorized=True)]))

    def test_coverage(self):
        from gsc_visibility import geo_track
        p = example("geo-track")
        day = p["dates"][0]
        p.update(timezone="UTC", dates=[day], observations=[dict(p["schedule"][0], date=day,
                 citations=["https://Example.ORG/Post"], mentions=["Example"])],
                 organic_leads=dict(domain="example.org", authorized=True, channel="Organic Search", timezone="UTC",
                 rows=[dict(page="https://example.org/Post", date=day, qualified_leads=2)]))
        result = geo_track(p)
        self.assertEqual(result["co_observations"]["unmatched"], 0)
        self.assertEqual(sum(x["partial"] for x in result["daily"]), 3)

class Routes(unittest.TestCase):
    def test_groups(self):
        from gsc_workspace import analyze_project, review_tasks
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root/"index.html").write_text('<a href="/about">Read</a><a href="/shop">Buy</a>')
            (root/"about.html").write_text("<title>About</title>")
            (root/"shop").mkdir()
            (root/"shop/index.html").write_text("<title>Shop</title>")
            name = "app/(team)/about/page.tsx"
            (root/name).parent.mkdir(parents=True)
            (root/name).write_text("example")
            args = SimpleNamespace(root=root, public=None, base="https://example.org", traffic=None,
                                   url_style="strip-html", slash_aliases=True, sources=None, allow_source=[name])
            r = analyze_project(args)
            self.assertEqual({p["path"]:p["depth"] for p in r["pages"]}, {"/":0,"/about":1,"/shop/":1})
            self.assertEqual(review_tasks(args,r)["tasks"][0]["source"], name)

class Timing(unittest.TestCase):
    def test_adaptive(self):
        from gsc_capture import _settle
        class Page:
            url = "http://localhost/"
            elapsed = 0
            def evaluate_handle(self, code):
                return self
            def evaluate(self, code):
                return int(self.elapsed >= 3300)
            def wait_for_timeout(self, ms):
                self.elapsed += ms
            def dispose(self):
                pass
        page = Page()
        self.assertEqual(_settle(page, 3750, float("inf"), page.url), (4250, 1, True))
        with self.assertRaises(TimeoutError):
            _settle(page, 3750, 0, page.url)
