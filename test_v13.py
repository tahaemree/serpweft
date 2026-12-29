import json
import unittest
from pathlib import Path

from gsc_workspace import repair_check


def example(name):
    return json.loads(Path(f"examples/{name}.json").read_text(encoding="utf8"))


class ReleaseTests(unittest.TestCase):
    def test_shared(self):
        for n in (2, 51, 1000):
            d = example("repair-check")
            for obj in (d["before"], d["after"]):
                obj["max_pages"] = 1
                for i in range(1, n):
                    obj["routes"]["by_url"][f"https://example.org/guides/{i}/"] = "src/test.tsx"
                    obj["routes"]["sources"][f"guides/{i}/index.html"] = "src/test.tsx"
                obj["review"].update(after_pages=n, evidence=dict(routes=n, status_observed=n, render_observed=n))
            proof = d["after"]["devices"]
            rows = [dict(proof["pages"][0], path=f"/guides/{i}/") for i in range(1, n)]
            proof["batches"] = [dict(commit=proof["commit"], pages=rows)]
            self.assertEqual(repair_check(d)["reasons"], [])
            rows.pop()
            self.assertTrue(repair_check(d)["blocking"])
            rows.append(proof["pages"][0])
            with self.assertRaises(ValueError):
                repair_check(d)

def pulse_fixture(temp):
    from email.message import Message
    from unittest.mock import patch
    from gsc_live import pulse
    import os
    calls=[]
    def http(url,headers):
     calls.append(url)
     h=Message()
     h["Content-Type"]="application/pdf" if url.endswith("pdf") else "text/html"
     return (404,h,'') if url.endswith("robots.txt") else (200,h,'<title>Test</title>')
    with patch.dict(os.environ,SERPWEFT_PULSE_DB=str((Path(temp)/'p.db').resolve()),SERPWEFT_WATCH_HOSTS="example.org"),patch("time.sleep"),patch("gsc_live.request",http):
     p=dict(authorized=True,host="example.org",pages=[dict(url="https://example.org/"+s,indexable=True,canonical=None) for s in ("a.pdf","z")])

     return pulse(p, now=100), pulse(p, now=101)


class PulseTest(unittest.TestCase):
    def test_isolation(self):
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            first, second = pulse_fixture(temp)
            self.assertEqual(first["retries"][0]["due"], 1000)
            self.assertEqual(first["checked"][0]["url"], "https://example.org/z")
            self.assertEqual(second["requests"], 0)

class Quality(unittest.TestCase):
    def test_scope(self):
        from gsc_competition import provider_matrix
        p = example("provider-matrix")
        p["responses"][1]["target"] = "https://example.org/"
        self.assertEqual(len(provider_matrix(p)["series"]), 1)
        p["responses"][0]["as_of"] = "n/a"
        self.assertEqual(provider_matrix(p)["blocking"], 1)

    def test_uncertainty(self):
        from gsc_study import business_outcomes
        d = example("outcomes")
        self.assertEqual(business_outcomes(d)["metrics"]["key_events"]["status"], "zero_variance_warning")
        for field, value in (("crm", None), ("gsc", dict(data_state="all", overlap=True))):
            with self.assertRaises(ValueError):
                business_outcomes(dict(d, **{field: value}))

class Render(unittest.TestCase):
    def test_same_change(self):
        for field in ("robots", "resolved_canonical"):
            d = example("repair-check")
            row = d["after"]["devices"]["pages"][0]
            row["mobile_script"] = row["desktop_script"] = dict(changed_fields=[field])
            self.assertIn("required_devices", repair_check(d)["reasons"])

class Project(unittest.TestCase):
    def test_analysis(self):
        import tempfile
        from types import SimpleNamespace
        from gsc_workspace import analyze_project
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root/"dist").mkdir()
            (root/"package.json").write_text('{"dependencies":{"astro":"*"}}')
            (root/"dist/index.html").write_text("<title>Test</title>")
            (root/"dist/robots.txt").write_text("User-agent: *\nDisallow: /")
            (root/"stats").write_text('{"/":[20,5]}')
            args = SimpleNamespace(root=root, public=None, traffic=root/"stats", base="https://example.org")
            report = analyze_project(args)
            self.assertEqual(report["framework"], "astro")
            self.assertEqual(report["pages"][0]["lost_clicks"], 15)
            self.assertEqual(report["pages"][0]["findings"][-1]["code"], "robots_disallow")

class Tasks(unittest.TestCase):
    def test_authorized(self):
        from types import SimpleNamespace
        from gsc_workspace import review_tasks
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root/"app").mkdir()
            (root/"app/page.tsx").write_text("source")
            args = SimpleNamespace(root=root, allow_source=["app/page.tsx"], sources=None)
            page = dict(file="out/index.html", path="/", findings=[dict(code="noindex")])
            plan = review_tasks(args, dict(pages=[page, dict(page, path="/other")]))
            self.assertEqual(plan["unresolved"], ["/other"])
            self.assertEqual(plan["tasks"][0]["source"], "app/page.tsx")

class Graph(unittest.TestCase):
    def test_targets(self):
        from unittest.mock import patch
        from email.message import Message
        from gsc_live import crawl, edge_csv
        import os
        root = "https://example.org/"
        def fetch(url):
            headers = Message()
            headers["Content-Type"] = "text/html"
            if url.endswith("robots.txt"):
                return 404, headers, ""
            html = ('<link rel="alternate" hreflang="tr" href="https://example.org/tr">'
                    '<link rel="canonical" href="/tr"><a href="/tr">TR</a><a href="/?page=2">Next</a>')
            return 200, headers, html if url == root else '<meta name="robots" content="noindex">'
        with patch.dict(os.environ, SERPWEFT_WATCH_HOSTS="example.org"), patch("time.sleep"), patch("gsc_live.request", fetch):
            report = crawl(dict(authorized=True, host="example.org", seeds=[root], budget=5, pagination=True))
        codes = report["pages"][root]["codes"]
        self.assertIn("hreflang_missing_return", codes)
        self.assertIn("canonical_target_not_indexable", codes)
        self.assertIn(root+"?page=2", report["pages"])
        self.assertEqual(len(edge_csv(dict(links={root:[root+str(i) for i in range(1000)]})).splitlines()), 1001)

class Visibility(unittest.TestCase):
    def test_baseline(self):
        from gsc_visibility import geo_track
        d = example("geo-track")
        d["dates"] = d["dates"][:1]
        d["observations"] = [dict(row, date=d["dates"][0], topic=row["topic"].upper(),
                                  sentiment=None, citations=[], mentions=[d["brand"],"Rival"])
                             for row in d["schedule"]]
        report = geo_track(d)
        self.assertEqual(report["windows"], [])
        self.assertEqual(report["daily"][0]["mention_share"]["example.org"], .5)
        self.assertEqual(report["daily"][0]["unknown"], 1)
        with self.assertRaises(ValueError):
            geo_track(dict(d, authorized=False))

class Priorities(unittest.TestCase):
    def test_no_imputation(self):
        from gsc_workspace import workspace, priorities
        d = example("repair-check")["before"]
        task = workspace(d)["tasks"][0]
        rows = [dict(task, source="a", page=str(i), business=dict(key_events=i), traffic_clicks=None)
                for i in range(6)]
        self.assertEqual(priorities(rows, True)[0]["key_events"], 15)
        self.assertIsNone(priorities(rows, False)[0]["key_events"])
        self.assertIsNone(priorities(rows, True)[0]["clicks"])
        self.assertEqual(len(priorities([dict(r, source=r["page"]) for r in rows], True)), 5)

    def test_wide_schedule(self):
        from gsc_visibility import geo_track
        d = example("geo-track")
        d["schedule"] = [dict(d["schedule"][0], prompt_id=str(i)) for i in range(1000)]
        d.update(dates=d["dates"][:1], observations=[])
        self.assertEqual(geo_track(d)["missing"], 1000)

class Digest(unittest.TestCase):
    def test_private(self):
        import os
        import tempfile
        from unittest.mock import patch
        from email.message import Message
        from gsc_live import pulse
        h = Message()
        h["Content-Type"] = "text/html"
        def fetch(url, headers):
            return (404, h, "") if url.endswith("robots.txt") else (410, h, "")
        data = dict(host="example.org", authorized=True, pages=[
            dict(url="https://example.org/private", indexable=True, canonical=None)])
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ,
                SERPWEFT_WATCH_HOSTS="example.org", SERPWEFT_PULSE_DB=str(Path(temp)/"state"),
                SERPWEFT_PULSE_NOTIFY="1", SERPWEFT_NOTIFY="slack"), patch("time.sleep"), patch(
                "gsc_live.request", fetch), patch("gsc_live.notify_counts") as send:
            send.side_effect = ValueError("offline")
            with self.assertRaises(ValueError):
                pulse(data, now=100)
            send.side_effect = None
            result = pulse(data, now=101)
            self.assertGreater(result["week"]["opened"], 0)
            self.assertNotIn("private", str(send.call_args))
            self.assertGreater(result["delivered"], 0)
            self.assertEqual(pulse(data, now=102)["delivered"], 0)

class Reports(unittest.TestCase):
    def test_redaction(self):
        from gsc_dashboard import brief, dashboard
        d = example("dashboard")
        private = dashboard(d)
        public = brief(d)
        self.assertIn("Where to start", private)
        self.assertIn("Decision brief", public)
        for field in ("client", "page", "commit", "site_url"):
            self.assertNotIn(d["workspace"][field], public)

class Checkpoint(unittest.TestCase):
    def test_resume(self):
        from email.message import Message
        from unittest.mock import patch
        import tempfile
        import os
        from gsc_live import crawl
        requests = []
        def fetch(url):
            h = Message()
            h["Content-Type"] = "text/html"
            if url.endswith("robots.txt"):
                return 404, h, ""
            requests.append(url)
            return 200, h, '<a href="/second">Next</a>'
        root = "https://example.org/"
        d = dict(authorized=True, host="example.org", seeds=[root], budget=2, run_id="trial")
        with (tempfile.TemporaryDirectory() as temp, patch.dict(os.environ,
                SERPWEFT_WATCH_HOSTS="example.org", SERPWEFT_CRAWL_DB=str(Path(temp)/"scan")),
                patch("time.sleep"), patch("gsc_live.request", fetch)):
            self.assertEqual(crawl(d)["pending"], 1)
            self.assertEqual(len(crawl(d)["pages"]), 2)
            self.assertEqual(crawl(d)["requests"], 1)
            self.assertEqual(requests, [root, root+"second"])
            with self.assertRaises(ValueError):
                crawl(dict(d, depth=2))

class Compression(unittest.TestCase):
    def test_limit(self):
        import gzip
        from gsc_live import _bounded_gzip
        sample = gzip.compress(b"hello")
        self.assertEqual(_bounded_gzip(sample, 5), b"hello")
        for data in (sample[:-1], sample+sample, gzip.compress(b"hello!")):
            with self.assertRaises(ValueError):
                _bounded_gzip(data, 5)

class ReportFlow(unittest.TestCase):
    def test_graph(self):
        import tempfile
        from types import SimpleNamespace
        from gsc_workspace import analyze_project
        from gsc_dashboard import project_report
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root/"index.html").write_text('<title>Example</title><a href="/a.html">A</a>')
            (root/"a.html").write_text("<title>Example</title>")
            (root/"b.html").write_text("<title>B</title>")
            args = SimpleNamespace(root=root, public=None, traffic=None, base="https://example.org")
            result = analyze_project(args)
            rows = {p["path"]:p for p in result["pages"]}
            self.assertEqual(rows["/a.html"]["depth"], 1)
            self.assertEqual(rows["/a.html"]["inbound"], 1)
            self.assertIsNone(rows["/b.html"]["depth"])
            self.assertIn("shared_title", project_report(result))
            self.assertIn("unreached", project_report(result))

class Outcomes(unittest.TestCase):
    def test_co_observation(self):
        from gsc_visibility import geo_track
        d = example("geo-track")
        url = "https://example.org/post"
        alias = "http://www.example.org/post"
        day = d["dates"][0]
        d.update(timezone="UTC", verified_aliases={alias:url}, dates=[day],
                 observations=[dict(d["schedule"][0], date=day, citations=[alias,url], mentions=[])],
                 organic_leads=dict(authorized=True, domain="example.org", channel="Organic Search", timezone="UTC",
                                    rows=[dict(date=day, page=url, qualified_leads=4)]))
        joint = geo_track(d)["co_observations"]
        self.assertFalse(joint["causal"])
        self.assertEqual(joint["rows"][0]["cited_answers"], 1)
        d["verified_aliases"][alias] = "https://example.net/"
        with self.assertRaises(ValueError):
            geo_track(d)
