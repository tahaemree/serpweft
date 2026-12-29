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


class Joins(unittest.TestCase):
    def test_joint(self):
        from gsc_visibility import geo_track
        p=example('geo-track')
        p['market']=example('market-history')
        for b in p['market']['exports']:
         b.update(locale="tr-TR",device="mobile")
         b['keywords'][1]['url']='https://example.net/'
        p.update(timezone="UTC",organic_leads=dict(domain="example.org",timezone="UTC",authorized=True,channel="Organic Search",rows=[dict(date=p['dates'][0],page="https://example.org/",qualified_leads=1)]))

        result = geo_track(p)
        self.assertTrue(result["market"]["rows"])
        self.assertTrue(any(not row["own"] for row in result["market"]["rows"]))

class Coverage(unittest.TestCase):
    def test_stale(self):
        from gsc_competition import market_inbox
        with tempfile.TemporaryDirectory() as d:
            r = market_inbox(example("market-history"), Path(d), "2026-01-03")
            self.assertEqual(r["opportunities"], [])

    def test_empty(self):
        from gsc_study import follow_up
        p = example("follow-up")
        p["observations"][0]["pages"] = {}
        self.assertEqual(follow_up(p)["timeline"][1]["status"], "insufficient")

class Graph(unittest.TestCase):
    def test_indirect(self):
        from gsc_workspace import compare_plans
        old=dict(scope={},sources={"a":"before"},tasks=[dict(source="a",routes=["/a"],priority="P1")],evidence={"/a":[["title",""]],"/b":[["unverified_link","/t"]]},unresolved=[],skipped=0,sitemap=[])
        new=dict(old,sources={"a":"after"},tasks=[],evidence={"/a":[],"/b":[]})

        self.assertEqual(compare_plans(old,new)["reasons"], [])
        old["graph"] = {"/":{"links":["/b"]}, "/b":{"links":[], "clicks":None}}
        new["graph"] = {"/":{"links":[]}, "/b":{"links":[]}}
        self.assertIn("unknown_traffic_path_loss", compare_plans(old,new)["reasons"])
        old["evidence"]["/b"] = [["title",""]]
        self.assertIn("unverified_improvement", compare_plans(old,new)["reasons"])

class Chunks(unittest.TestCase):
    def test_scope(self):
        from gsc_evidence import render_inbox
        data = dict(example("render-review"), run_id="one")
        rows = data.pop("captures")
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            for i,row in enumerate(rows):
                (folder/f"{i}.json").write_text(json.dumps(dict(run_id="one", captures=[row])))
            self.assertFalse(render_inbox(data,folder)["missing_count"])
            with self.assertRaises(ValueError):
                render_inbox(dict(data,run_id="other"),folder)
            (folder/"extra.json").write_bytes((folder/"0.json").read_bytes())
            with self.assertRaises(ValueError):
                render_inbox(data,folder)

class Timing(unittest.TestCase):
    def test_premature(self):
        from unittest.mock import MagicMock
        from gsc_capture import _settle
        page = MagicMock(url="site")
        page.evaluate_handle.return_value.evaluate.return_value = [0,"true"]
        self.assertEqual(_settle(page,3750,float("inf"),"site",True)[0],8000)

class Diagnostics(unittest.TestCase):
    def test_scope(self):
        from test_first_use import _load_module
        server = _load_module()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"crawl.json"
            p.write_text(json.dumps(dict(pages={"https://example.org/":{"state":"observed"}},
                frontier=[], pending=0, stop=None, deferred_until=None, queue_limit=False,
                incomplete=True, sitemap_unreached=["https://example.org/a"])))
            with patch.dict(os.environ,SERPWEFT_CRAWL_REPORT=str(p)):
                self.assertEqual(server._crawl_summary("sc-domain:example.org")["actions"],["review_sitemap_seeds"])
                with self.assertRaises(ValueError):
                    server._crawl_summary("sc-domain:example.net")

class Batch(unittest.TestCase):
    def test_preflight(self):
        from gsc_live import provider_batch
        job = dict(provider="semrush",target="https://example.org/",estimated_cents=3)
        jobs = [job,dict(job,database="tr")]
        with patch("gsc_live.request") as http:
            with self.assertRaises(ValueError):
                provider_batch(dict(items=jobs,budget_cents=5,execute=True))
            self.assertEqual(provider_batch(dict(items=jobs,budget_cents=6))["estimated_cents"],6)
            http.assert_not_called()

class Sample(unittest.TestCase):
    def test_citations(self):
        from gsc_live import geo_sample
        p = example("geo-sample")
        self.assertEqual(geo_sample(p)["requests"],0)
        part = dict(type="output_text",text="Example response",
                    annotations=[dict(type="url_citation",url="https://example.org/")])
        raw = dict(status="completed",output=[dict(type="web_search_call",status="completed"),
                    dict(type="message",content=[part])])
        with patch.dict(os.environ,SERPWEFT_OPENAI_KEY="dummy-test"), patch("gsc_live._reserve",return_value={}), patch(
                "gsc_live.request",return_value=(200,None,json.dumps(raw))):
            row = geo_sample(dict(p,execute=True))["observations"][0]
            self.assertEqual(row["mentions"],["example"])
            self.assertNotIn("answer",row)
            self.assertEqual(row["citations"],["https://example.org/"])

class Content(unittest.TestCase):
    def test_independent(self):
        from gsc_verify import content_map
        data = example("content-map")
        data["benchmarks"] = [dict(authorized=True,url="https://"+host+"/",query="kahve ücret",
            headings=["kahve"],text="kahve arabica") for host in ("example.net","example.com")]
        row = content_map(data)["pages"][0]["comparison"]
        self.assertEqual(row["shared_gaps"], [dict(term="arabica",domains=2)])
        self.assertEqual(row["missing_heading_terms"], ["kahve"])
        data["benchmarks"][0]["authorized"] = False
        with self.assertRaises(ValueError):
            content_map(data)

class History(unittest.TestCase):
    def test_history(self):
        from gsc_live import pulse
        h = Message()
        h["Content-Type"] = "text/html"
        bodies = iter(["one","two","two"])
        def get(url,headers):
            if url.endswith("robots.txt"):
                return 404,h,""
            return 200,h,"<title>"+next(bodies)+"</title>"
        data = dict(authorized=True, host="example.org",interval_seconds=60,
                    pages=[dict(url="https://example.org/",indexable=True,canonical=None)])
        with tempfile.TemporaryDirectory() as tmp, patch("time.sleep"), patch("gsc_live.request",get), patch.dict(
                os.environ,SERPWEFT_PULSE_DB=str(Path(tmp).resolve()/"jobs.db"),SERPWEFT_WATCH_HOSTS="example.org"):
            rows = [pulse(data,now=t)["checked"][0] for t in (100,160,220)]
            self.assertEqual([r["changed"] for r in rows],[[],["title"],[]])
            self.assertEqual(rows[-1]["revisions"],[160,100])

class Recheck(unittest.TestCase):
    @patch.dict(os.environ, GIT_CONFIG_COUNT="0")
    def test_disposable(self):
        import subprocess
        from hashlib import sha256
        from gsc_release import rehearse
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/"repo"
            root.mkdir()
            def git(*args):
                result = subprocess.run(["git", *args],cwd=root,capture_output=True)
                self.assertEqual(result.returncode,0,result.stderr)
            git("init")
            git("config","commit.gpgsign","false")
            src=root/"index.html"
            src.write_bytes(b'<title>Base</title><meta name="robots" content="noindex">')
            git("add",".")
            git("-c","user.name=Test","-c","user.email=t@example.org","commit","-m","test")

            from gsc_workspace import analyze_project, review_tasks
            args=SimpleNamespace(root=root,public=None,base="https://example.org",traffic=None,
                                 allow_source=["index.html"],sources=None)
            plan=review_tasks(args,analyze_project(args))
            hook=Path(tmp)/"verify.py"
            hook.write_text("pass")
            for html,stop in [("<title>Base</title>",0),("<title>Changed</title><meta name=robots content=noindex>",1)]:
                raw=json.dumps({"index.html":html}).encode()
                r=rehearse(root,plan,raw,args.allow_source,sha256(raw).hexdigest(),hook,recheck=True)
                self.assertEqual(r["blocking"],stop)
                self.assertEqual(bool(r["review_draft"]),not stop)

class Agreement(unittest.TestCase):
    def test_disagreement(self):
        from gsc_ops import pilot
        row = dict(project="a",pr="1",production=True,seconds=1,reviewer="A",second_reviewer="B",
                   labels=[dict(id="x",rule="robots",verdict="confirmed",second_verdict="missed")])
        self.assertEqual(pilot(dict(reviews=[row]))["field"]["disagreements"],1)
        with self.assertRaises(ValueError):
            pilot(dict(reviews=[dict(row,second_reviewer="a")]))
