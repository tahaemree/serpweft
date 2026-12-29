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
                return [int(self.elapsed >= 3300), "true"]
            def wait_for_timeout(self, ms):
                self.elapsed += ms
            def dispose(self):
                pass
        page = Page()
        self.assertEqual(_settle(page, 3750, float("inf"), page.url), (4250, 1, True))
        with self.assertRaises(TimeoutError):
            _settle(page, 3750, 0, page.url)

class Scheduler(unittest.TestCase):
    def test_fairness(self):
        import os
        from email.message import Message
        from gsc_live import crawl, crawl_many
        seen = []
        def fetch(url):
            h = Message()
            h["Content-Type"] = "text/html"
            h["Retry-After"] = "120"
            seen.append(url)
            if url.endswith("robots.txt"):
                return 404,h,""
            return (503,h,"") if url.endswith("/a") else (200,h,"<title>OK</title>")
        base = "https://example.org/"
        d = dict(authorized=True, host="example.org", run_id="fair", seeds=[base+"a",base+"b"], budget=3)
        with (tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, SERPWEFT_WATCH_HOSTS="example.org",
              SERPWEFT_CRAWL_DB=str(Path(tmp)/"scan")), patch("time.sleep"), patch("gsc_live.request", fetch),
              patch("time.time", return_value=100) as clock):
            self.assertEqual(crawl(d)["deferred_until"], 220)
            self.assertEqual(crawl(d)["requests"], 0)
            clock.return_value = 221
            self.assertEqual(crawl(d)["pages"][base+"b"]["status"], 200)
            clock.return_value = 342
            self.assertEqual(crawl(d)["pages"][base+"a"]["state"], "quarantined")
            self.assertEqual(seen.count(base+"b"), 1)
            with self.assertRaises(ValueError):
                crawl_many(dict(sites=[d,d]))

class Architecture(unittest.TestCase):
    def test_weight(self):
        from gsc_workspace import analyze_project
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            text = " ".join(str(i) for i in range(200))
            (root/"index.html").write_text('<a href="/a.html">A</a><a href="/b.html" rel="nofollow">B</a>')
            for name in ("a.html","b.html"):
                (root/name).write_text(text+name)
            (root/"sitemap.xml").write_text("<urlset><url><loc>https://example.org/missing</loc></url></urlset>")
            result = analyze_project(SimpleNamespace(root=root, public=None, traffic=None, base="https://example.org"))
            a,b = sorted((p for p in result["pages"] if p["path"]!="/"),key=lambda p:p["path"])
            self.assertIsNone(b["depth"])
            self.assertGreater(a["internal_weight"], b["internal_weight"])
            self.assertEqual(b["similar_to"]["path"], a["path"])
            self.assertEqual(result["sitemap_findings"][0]["code"],"sitemap_missing_file")

class Impact(unittest.TestCase):
    def test_risk(self):
        from gsc_workspace import impact
        item = [dict(code="noindex")]
        self.assertEqual(impact([10000,10000],item)["priority"], "P0")
        self.assertNotEqual(impact(dict(indexable=False),item)["priority"], "P0")
        r = impact(dict(clicks=[100,60], impressions=[1000,800], key_events=[20,9]), [])
        self.assertEqual(r["lost_events"],11)
        self.assertEqual(r["click_change"], dict(impressions=-20, ctr=-20))
        self.assertFalse(r["causal"])
        with self.assertRaises(ValueError):
            impact(dict(clicks=[50,10], impressions=[0,20]), [])

class Market(unittest.TestCase):
    def test_history(self):
        from gsc_competition import market_history
        d = example("market-history")
        output = market_history(d)
        self.assertEqual(output["timeline"][-1]["change"]["backlink_gaps"], 1)
        self.assertEqual(next(s["change"] for s in output["series"] if s["host"]=="example.org"), 3)
        d["exports"][1]["keywords"].pop(0)
        self.assertIsNone(next(s["change"] for s in market_history(d)["series"] if s["host"]=="example.org"))
        d["exports"][0]["device"] = "mobile"
        with self.assertRaises(ValueError):
            market_history(d)

class CitationMonitor(unittest.TestCase):
    def test_gap(self):
        from gsc_visibility import geo_inbox
        panel = example("geo-track")
        panel["dates"] = ["2026-01-01"]
        panel["schedule"] = [dict(panel["schedule"][0], prompt_id=str(i)) for i in range(10)]
        panel["observations"] = [dict(r, date="2026-01-01", mentions=[], citations=[
            "https://example.org/a","https://example.org/b"]) for r in panel["schedule"]]
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            rows = [dict(r,date="2026-01-02",citations=[]) for r in panel["observations"]]
            (folder/"02.json").write_text(json.dumps(dict(panel,observations=rows)))
            result = geo_inbox(panel,folder,"2026-01-03")
            self.assertEqual(result["daily"][0]["sources"]["example.org"],10)
            self.assertEqual(result["alerts"][0]["delta_pp"],-100)
            self.assertEqual(result["missing"],10)
            self.assertIsNone(result["daily"][-1]["citation_delta_pp"])

class Agent(unittest.TestCase):
    def test_diff(self):
        from gsc_workspace import compare_plans
        old = dict(scope={}, sources={"a":"x"}, evidence={"/":[("noindex","")]}, skipped=0,
                   unresolved=[], sitemap=[], tasks=[dict(source="a", routes=["/"],priority="P0")])
        new = dict(old, sources={"a":"y"}, evidence={"/":[]}, tasks=[])
        self.assertEqual(compare_plans(old,new)["reasons"], [])
        for change in (dict(skipped=1),dict(evidence={}),dict(evidence={"/":[("unverified_link","/bad")]}),
                       dict(sources=old["sources"]),dict(sitemap=[{"code":"sitemap_invalid"}])):
            self.assertTrue(compare_plans(old,dict(new,**change))["reasons"])

class Panels(unittest.TestCase):
    def test_private_output(self):
        from gsc_dashboard import project_report
        from gsc_workspace import analyze_project
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root/"index.html").write_text("<title>About</title>")
            data = analyze_project(SimpleNamespace(root=root,public=None,base="https://example.org",traffic=None))
            html = project_report(dict(data,build="<img src=x>"))
            self.assertIn("data-depth",html)
            self.assertIn("data-level",html)
            self.assertNotIn("<img src=x>",html)
            self.assertIn("Content-Security-Policy",html)

class BenchmarkTests(unittest.TestCase):
    def test_offline_replay(self):
        from scripts.benchmark14 import scale, mutations
        self.assertEqual(scale(31)["edges"], 30)
        self.assertEqual(mutations(2)["detected"], 10)

class ReviewBoundaries(unittest.TestCase):
    def test_query_only(self):
        from gsc_workspace import analyze_project
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root/"index.html").write_text('<a href="/shop?page=2&token=private">Item</a>')
            (root/"shop.html").write_text("<title>Shop</title>")
            args = SimpleNamespace(root=root, public=None, base="https://example.org", traffic=None,
                                   url_style="strip-html")
            report = analyze_project(args)
            shop = next(p for p in report["pages"] if p["path"] == "/shop")
            codes = {i["code"] for i in shop["findings"]}
            self.assertIn("query_only", codes)
            self.assertNotIn("unreached", codes)
            self.assertIsNone(shop["depth"])
            self.assertNotIn("private", json.dumps(report))

    def test_every_changed_source_needs_evidence(self):
        from gsc_workspace import compare_plans
        old = dict(scope={}, sources={"a":"x","b":"x"}, skipped=0, unresolved=[], sitemap=[],
                   evidence={r:[("issue","")] for r in ("a","b")},
                   tasks=[dict(source=r, routes=[r], priority="P2") for r in ("a","b")])
        new = dict(old, sources={"a":"y","b":"y"}, evidence={"a":[], "b":[("issue","")]})
        self.assertIn("unverified_improvement", compare_plans(old,new)["reasons"])
