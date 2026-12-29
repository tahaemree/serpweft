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

class Identity(unittest.TestCase):
    def test_nested(self):
        from gsc_workspace import analyze_project, review_tasks
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            name = "src/app/(marketing)/(landing)/page.tsx"
            (root/name).parent.mkdir(parents=True)
            (root/name).write_text("test")
            (root/"index.html").write_text("<title>Page</title>")
            args = SimpleNamespace(root=root,public=None,base="https://example.org",sources=None,traffic=None,allow_source=[name])
            self.assertFalse(review_tasks(args,analyze_project(args))["unresolved"])

    def test_market(self):
        from gsc_competition import market_history
        d = example("market-history")
        for batch,host in zip(d["exports"],["Example.org","example.org"]):
            batch["keywords"][0]["url"]="https://"+host+"/Beans/"
        row = next(x for x in market_history(d)["series"] if x["host"]=="example.org")
        self.assertIs(row["url_changed"],False)
        self.assertIn("/Beans/", next(iter(row["points"].values()))["url"])

    def test_mentions(self):
        from gsc_visibility import geo_import
        p = example("geo-track")
        r = p["observations"][0]
        r["mentions"]=["Acme","Beta"]
        result = geo_import(p,[dict(p,observations=[dict(r,mentions=["Beta","Acme"])])])
        self.assertEqual(len(result["observations"]),len(p["observations"]))

class Ownership(unittest.TestCase):
    def test_url_only(self):
        from gsc_workspace import repair_check
        d = example("repair-check")
        row = d["before"]["review"]["regressions"][0]
        del row["file"]
        self.assertEqual(repair_check(d)["next_step"], "human_review")
        row["url"] = "https://example.org/other/"
        self.assertEqual(repair_check(d)["next_step"], "stop")

class LateRender(unittest.TestCase):
    def test_ready_signal(self):
        from gsc_capture import _settle
        class Page:
            url = "http://localhost/"
            def evaluate_handle(self, code):
                return self
            def evaluate(self, code):
                return [int(self.elapsed>=4600),self.signal]
            def wait_for_timeout(self, ms):
                self.elapsed += ms
            def dispose(self):
                pass
        page=Page()
        for signal,expected in ((None,(5000,1,False)),("true",(3750,0,True)),("false",(5000,1,False))):
            page.elapsed,page.signal=0,signal
            self.assertEqual(_settle(page,3750,float("inf"),page.url),expected)

class RenderReview(unittest.TestCase):
    def test_deltas(self):
        from gsc_evidence import render_review
        p = example("render-review")
        self.assertFalse(render_review(p)["blocking"])
        p["captures"][1]["dom"] += '<meta name="robots" content="noindex">'
        r = render_review(p)
        self.assertTrue(r["blocking"])
        self.assertIn("robots",r["rows"][1]["delta"]["changed_fields"])
        self.assertNotIn("Office",json.dumps(r))
        p["captures"].pop()
        self.assertTrue(render_review(p)["partial"])
        p["captures"][0]["html"] += "x"
        with self.assertRaises(ValueError):
            render_review(p)
        p = example("render-review")
        p["captures"] = [p["captures"][0]]*2
        with self.assertRaises(ValueError):
            render_review(p)

class Graph(unittest.TestCase):
    def test_loss(self):
        from gsc_workspace import simulate_links
        plan = dict(skipped=0, graph={
            "/":dict(links=["/a","/b"],clicks=None),
            "/a":dict(links=["/b"],clicks=0),
            "/b":dict(links=[],clicks=40)})
        spec = dict(plan=plan, remove=[["/","/b"]])
        result = simulate_links(spec)
        row = next(r for r in result["changes"] if r["route"]=="/b")
        self.assertEqual(row["depth"], [1,2])
        self.assertEqual(result["exposed_clicks"],40)
        self.assertEqual(len(plan["graph"]["/"]["links"]),2)
        with self.assertRaises(ValueError):
            simulate_links(dict(spec,remove=[["/a","/"]]))

class Market(unittest.TestCase):
    def test_daily(self):
        from gsc_competition import market_inbox
        p = example("market-history")
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            day = "2026-01-03"
            r = market_inbox(p, folder, day)
            self.assertEqual(r["missing_days"],[day])
            self.assertTrue(all(i["change"] is None for i in r["series"]))
            last = dict(p["exports"][-1],as_of=day)
            (folder/"one.json").write_text(json.dumps(last))
            result = market_inbox(p,folder,day)
            self.assertEqual(result["opportunities"][0]["gap"],6)
            self.assertFalse(result["blocking"])
            (folder/"two.json").write_text(json.dumps(last))
            with self.assertRaises(ValueError):
                market_inbox(p,folder,day)

class Citations(unittest.TestCase):
    def test_join_and_private_answers(self):
        from gsc_visibility import geo_import, geo_track, citation_interval
        p = example("geo-track")
        row = p["observations"][0]
        row.pop("mentions")
        row["answer"] = "Private Example, Rivalry"
        row["citations"] = ["https://example.org/beans"]
        p["market"] = example("market-history")
        merged = geo_import(p,[])
        self.assertNotIn("Private",json.dumps(merged))
        self.assertEqual(merged["observations"][0]["mentions"],["example"])
        self.assertFalse(geo_track(merged)["market"]["aligned"])
        for export in merged["market"]["exports"]:
            export.update(locale="tr-TR",device="mobile")
        result = geo_track(merged)
        self.assertTrue(any(r["cited_answers"] for r in result["market"]["rows"]))
        self.assertIsNone(citation_interval(0,0))
        self.assertEqual(citation_interval(0,10),[0,0.277533])

class Frameworks(unittest.TestCase):
    def test_verified_only(self):
        from gsc_workspace import analyze_project, review_tasks
        from gsc_frameworks import frameworks
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            base="https://example.org"
            name="src/pages/index.astro"
            (root/name).parent.mkdir(parents=True)
            (root/name).write_text("test")
            (root/"index.html").write_text("<title>Page</title>")
            args=SimpleNamespace(root=root,public=None,base=base,sources=root/"map.json",traffic=None,allow_source=[name])
            report=analyze_project(args)
            config=dict(framework="astro",files=[name],pages={base+"/":"index.html"})
            args.sources.write_text(json.dumps(frameworks(config)))
            self.assertEqual(review_tasks(args,report)["unresolved"],["/"])
            config["manifest"]={base+"/":name}
            args.sources.write_text(json.dumps(frameworks(config)))
            self.assertEqual(review_tasks(args,report)["tasks"][0]["ownership"]["/"],"manifest")
            report["origin"]="https://example.com"
            with self.assertRaises(ValueError):
                review_tasks(args,report)

class Rehearsal(unittest.TestCase):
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
            src=root/"a.html"
            src.write_bytes(b"old")
            git("add",".")
            git("-c","user.name=Test","-c","user.email=t@example.org","commit","-m","test")
            plan=dict(sources={"a.html":sha256(b"old").hexdigest()},tasks=[dict(source="a.html")],
                      unresolved=[],skipped=0,next_step="human_review")
            raw=b'{"a.html":"new"}'
            hook=Path(tmp)/"verify.py"
            hook.write_text("from pathlib import Path\nassert Path('a.html').read_bytes()==b'new'")
            with self.assertRaises(ValueError):
                rehearse(root,plan,raw,["a.html"],"wrong",hook)
            result=rehearse(root,plan,raw,["a.html"],sha256(raw).hexdigest(),hook)
            self.assertFalse(result["blocking"])
            self.assertEqual(src.read_bytes(),b"old")
            hook.write_text("raise SystemExit(1)")
            self.assertTrue(rehearse(root,plan,raw,["a.html"],sha256(raw).hexdigest(),hook)["blocking"])
            with self.assertRaises(ValueError):
                rehearse(root,plan,raw,["other"],sha256(raw).hexdigest(),hook)
            self.assertEqual(src.read_bytes(),b"old")

class Outcomes(unittest.TestCase):
    def test_windows(self):
        from gsc_study import follow_up
        p = example("follow-up")
        report = follow_up(p)
        self.assertEqual([r["status"] for r in report["timeline"]],["missing","measured","pending"])
        self.assertFalse(report["causal"])
        self.assertIsNone(report["timeline"][1]["outcome"]["scenario"])
        with self.assertRaises(ValueError):
            follow_up(dict(p,as_of="2026-01-03"))
        with self.assertRaises(ValueError):
            follow_up(dict(p,observations=p["observations"]*2))

class Trials(unittest.TestCase):
    def test_detectors(self):
        from scripts.corpus15 import evaluate
        from scripts.labels15 import review
        from scripts.repair_pilot import trial
        from hashlib import sha256
        with tempfile.TemporaryDirectory() as d:
            body = b"<title>Shop</title><img src='/shop.png'>"
            path = Path(d)/sha256(body).hexdigest()
            path.write_bytes(body)
            row = evaluate(path)
            self.assertEqual(sum(row["results"].values()),10)
            sheet = review([row])
            with self.assertRaises(ValueError):
                review([row],sheet)
            sheet[0]["present"]=True
            self.assertEqual(review([row],sheet)["tp"],1)
            path.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                evaluate(path)
        trial("nuxt","pages/index.vue",1)

class ProjectReview(unittest.IsolatedAsyncioTestCase):
    async def test_scoped_plan(self):
        from test_gsc_server import _load_module
        from gsc_workspace import analyze_project,review_tasks
        site="sc-domain:example.org"
        m=_load_module({"GSC_ALLOWED_SITES":site})
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            url="https://example.org/"
            args=SimpleNamespace(root=root,public=None,base=url,traffic=None,allow_source=["index.html"],sources=None)
            def save(name,body):
                (root/"index.html").write_text(body)
                plan=review_tasks(args,analyze_project(args))
                (root/name).write_text(json.dumps(plan))
                return str(root/name)
            old=save("before.json",'<meta name="robots" content="noindex"><title>Old</title>')
            new=save("after.json","<title>New</title>")
            with patch.dict(os.environ,SERPWEFT_PLAN=old,SERPWEFT_CANDIDATE=new,GSC_EXPERIMENTS_DIR=""):
                result=await m.review_project_change(site,url)
                self.assertEqual(result["next_step"],"verify_devices_and_git")
                self.assertFalse(result["auto_publish"])
                self.assertEqual(result["comparison"]["cleared"],1)
                self.assertTrue((await m.review_project_change(site,url+"unknown")).is_error)
                self.assertTrue((await m.review_project_change(site,"https://example.com/")).is_error)

class CrawlPolicy(unittest.TestCase):
    def test_link_budget_and_429(self):
        from gsc_live import crawl
        base="https://example.org/"
        def fetch(url):
            h = Message()
            h["Content-Type"]="text/html"
            h["Retry-After"]="120"
            if url.endswith("robots.txt"):
                return 404,h,""
            if url==base:
                return 200,h,'<a rel="nofollow" href="/a">A</a><a href="/b">B</a>'
            return 429,h,""
        d = dict(authorized=True,host="example.org",run_id="cap",seeds=[base],budget=4,link_limit=1)
        with (tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,SERPWEFT_WATCH_HOSTS="example.org",
              SERPWEFT_CRAWL_DB=str(Path(tmp)/"db")),patch("time.sleep"),patch("gsc_live.request",fetch),
              patch("time.time",return_value=100) as clock):
            r = crawl(d)
            self.assertEqual(r["links"][base],[base+"b"])
            self.assertEqual(r["pages"][base]["omitted_links"],1)
            self.assertEqual(crawl(d)["requests"],0)
            for clock.return_value in (221,342):
                r=crawl(d)
            self.assertEqual(r["pages"][base+"b"]["state"],"quarantined")
            self.assertEqual(r["pending"],0)
            self.assertTrue(r["incomplete"])

class Daily(unittest.TestCase):
    def test_merged_inboxes(self):
        from contextlib import redirect_stdout
        import io
        import gsc_ops
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ("ai","market"):
                (folder/name).mkdir()
            p = example("geo-track")
            p["market"]=example("market-history")
            day="2026-01-03"
            d=dict(p["market"]["exports"][-1],as_of=day)
            (folder/"market/day.json").write_text(json.dumps(d))
            (folder/"panel.json").write_text(json.dumps(p))
            stream=io.StringIO()
            with redirect_stdout(stream), self.assertRaises(SystemExit) as exc:
                gsc_ops.main(["geo-track",str(folder/"panel.json"),"--inbox",str(folder/"ai"),
                              "--market-inbox",str(folder/"market"),"--through",day])
            self.assertEqual(exc.exception.code,1)
            report=json.loads(stream.getvalue())
            self.assertIn(day, report["market"]["unmatched_days"])
