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

class GitReview(unittest.TestCase):
    def test_git(self):
        import subprocess, sys
        env = {k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
        script = Path("scripts/pr_check.py").resolve()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            def git(*args):
                subprocess.check_output(["git","-c","user.name=Test","-c","user.email=test@example.org",
                                         "-c","commit.gpgsign=false",*args], cwd=root, env=env)
            git("init","-q")
            public = root/"public"
            public.mkdir()
            for i,meta in enumerate(("", '<meta name="robots" content="noindex">')):
                (public/"index.html").write_text("<title>Tea</title>"+meta+"<h1>Tea</h1>")
                git("add","public")
                git("commit","-qm",str(i))
            revision = subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,env=env,text=True).strip()
            (root/"config.json").write_text(json.dumps(dict(client="demo",page=BASE,site_url="sc-domain:example.org",
                commit=revision, routes=dict(by_url={BASE:"public/index.html"},sources={"index.html":"public/index.html"}))))
            cmd = [sys.executable,str(script),"--workspace","config.json","--baseline","HEAD~1","--base",BASE,
                   "--page",BASE,"--public","public","--output","result"]
            run = subprocess.run(cmd,cwd=root,capture_output=True,env=env)
            self.assertEqual(run.returncode,1,run.stderr)
            self.assertTrue((root/"result/review.json").exists(),run.stderr)
            report = json.loads((root/"result/review.json").read_text(encoding="utf8"))
            self.assertEqual(report["changed_files"],["public/index.html"])
            self.assertTrue(report["blocking"])
            self.assertTrue((root/"result/workspace.json").is_file())
            self.assertNotIn("public/index.html",(root/"result/summary.md").read_text(encoding="utf8"))

class Mobile(unittest.TestCase):
    def test_languages(self):
        from gsc_page import inspect_markup, search_language
        for tag in ("en","tr-tr","zh-hant-tw","x-default"):
            self.assertTrue(search_language(tag))
        for tag in ("zz-xx","en-uk","en-eu","tr-zz"):
            self.assertFalse(search_language(tag))
        doc = inspect_markup(BASE, '<head><link rel="alternate" hreflang="en" href="/en/"></head>')[0]
        self.assertIn("hreflang_relative", [r["code"] for r in doc["findings"]])

    def test_shadow(self):
        from gsc_capture import _read_dom_html
        from unittest.mock import Mock
        page = Mock()
        page.content.return_value = "<body></body>"
        page.evaluate.return_value = '<a href="/tea">Tea</a>'
        self.assertIn("/tea", _read_dom_html(page, 512)[0])
        self.assertEqual(_read_dom_html(page, 20)[1],"html_too_large")

class Matrix(unittest.TestCase):
    def test_series(self):
        from gsc_competition import provider_matrix
        from gsc_live import ENDPOINTS
        d = example("provider-matrix")
        kw = dict(keyword="tea",url=BASE,position=7,volume=42,previous_position=8,difficulty=15,
                  intent="i",serp_features="video")
        for name, result in [("dataforseo", dict(tasks=[dict(result=[dict(items=[dict(metrics=dict(organic=dict(count=4)))])])])),
                             ("semrush", [kw])]:
            d["responses"].append(dict(d["responses"][0],provider=name,endpoint=ENDPOINTS[name],result=result))
        groups = provider_matrix(d)["series"]
        self.assertEqual(len(groups),3)
        self.assertEqual(groups[0]["latest_delta"],4)
        self.assertIsNone(groups[1]["latest_delta"])
        for k in ("volume","difficulty","intent","previous_position","serp_features"):
            self.assertEqual(groups[2]["points"][0][k],kw[k])

class Budget(unittest.TestCase):
    def test_individual_limit(self):
        from gsc_live import _reserve, _approval
        import time
        plan = dict(estimated_cents=4)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, SERPWEFT_DAILY_CENTS="10",
                SERPWEFT_MONTHLY_CENTS="20", SERPWEFT_USER_DAILY_CENTS="5",
                SERPWEFT_LEDGER=str(Path(tmp).resolve()/"cost.db"), SERPWEFT_BUDGET_USER="one"):
            def reserve(i):
                os.environ["SERPWEFT_APPROVE"] = _approval(plan,str(int(time.time())+200),str(i)*32)
                return _reserve(plan)
            reserve(1)
            with self.assertRaises(ValueError):
                reserve(2)
            os.environ["SERPWEFT_BUDGET_USER"] = "two"
            self.assertEqual(reserve(3)["daily_remaining"],2)

class Monitoring(unittest.TestCase):
    def test_resume(self):
        from gsc_live import pulse
        h = Message()
        h["ETag"] = '"v1"'
        h["Content-Type"] = "text/html"
        h["Retry-After"] = "120"
        responses = iter([(200,h,'<meta name="robots" content="noindex">'),(304,h,""),(429,h,""),(200,h,"<p>ok</p>")])
        def get(url,headers):
            if url.endswith("robots.txt"):
                return 404,h,""
            item = next(responses)
            if item[0]==304:
                self.assertEqual(headers["If-None-Match"],'"v1"')
            return item
        d = dict(SCOPE,pages=[dict(url=BASE,indexable=True,canonical=None)],interval_seconds=60)
        with tempfile.TemporaryDirectory() as tmp, patch("time.sleep"),patch("gsc_live.request",get),patch.dict(
                os.environ,SERPWEFT_PULSE_DB=str(Path(tmp).resolve()/"jobs.db"),SERPWEFT_WATCH_HOSTS="example.org"):
            self.assertEqual(pulse(d,now=100)["new_alerts"],1)
            self.assertEqual(pulse(d,now=160)["events"],[])
            self.assertEqual(pulse(d,now=220)["deferred_until"],340)
            self.assertEqual(pulse(d,now=300)["requests"],0)
            self.assertEqual(pulse(d,now=340)["events"][0]["event"],"resolved")

class Business(unittest.TestCase):
    def test_matched(self):
        from gsc_study import business_outcomes
        d = example("outcomes")
        for key, metric in (("crm","qualified_leads"),("gsc","clicks")):
            d[key] = {k:d[k] for k in ("site_url","windows","study_digest","commit","device","locale","channel")}
            d[key].update(authorized=True,complete=True,search_type="web",data_state="final",overlap=False,
                pages={url:{p:{metric:1} for p in ("pre1","pre2","post")} for url in d["pages"]})
        results = business_outcomes(d)["metrics"]
        self.assertEqual(results["clicks"]["mean_difference"],0)
        self.assertEqual(results["qualified_leads"]["missing"],0)
        d["crm"]["locale"]="wrong"
        with self.assertRaises(ValueError):
            business_outcomes(d)

    def test_referrals(self):
        from gsc_value import value_report
        from test_v530 import _sample_data
        d = _sample_data()
        a = d["ai_referrals"] = dict(authorized=True,complete=True,timezone="UTC")
        for i,k in enumerate(("previous","current")):
            r = d["ga4"][k]
            a[k] = dict(start=r["start"],end=r["end"],
                        pages={url:dict(ai_sessions=i,all_sessions=4) for url in r["pages"]})
        self.assertEqual(value_report(d)["tasks"][0]["ai_referrals"]["share_delta_pp"],25)
        a["current"]["start"]="wrong"
        with self.assertRaises(ValueError):
            value_report(d)

class Handoff(unittest.TestCase):
    def test_real_diff_overrides_claim(self):
        from gsc_release import verify
        import subprocess, sys
        env = {k:v for k,v in os.environ.items() if not k.startswith(("GIT_", "SERPWEFT_"))}
        script = Path("gsc_server.py").resolve()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                return subprocess.check_output(["git","-c","user.name=Test","-c","user.email=test@example.org",
                    "-c","commit.gpgsign=false",*args], cwd=root, env=env, text=True).strip()
            git("init","-q")
            (root/"src").mkdir()
            path = root/"src/test.tsx"
            def commit(body):
                path.write_text(body)
                git("add","src")
                git("commit","-qm",body)
                return git("rev-parse","HEAD")
            d = example("repair-check")
            d["baseline"] = commit("baseline")
            for period in ("before","after"):
                obj = d[period]
                obj["review"]["baseline"] = d["baseline"]
                obj["commit"] = obj["review"]["commit"] = commit(period)
            def run(folder,code):
                obj["devices"]["commit"] = obj["commit"]
                (root/"input.json").write_text(json.dumps(d))
                proc = subprocess.run([sys.executable, str(script), "handoff","input.json",
                    "--allow-source","src/test.tsx","--output",folder], cwd=root, env=env,capture_output=True)
                self.assertEqual(proc.returncode,code,proc.stderr)
                return json.loads(proc.stdout)
            self.assertEqual(run("good",0)["next_step"],"human_review")
            self.assertTrue(verify(root/"good/candidate")["verified"])
            self.assertTrue(verify(root/"good")["verified"])
            from gsc_release import _seal
            with patch.dict(os.environ, SERPWEFT_HANDOFF_SHA256=_seal(root/"good").upper()):
                self.assertTrue(verify(root/"good")["verified"])
            repair = json.loads((root/"good/repair.json").read_bytes())
            (root/"good/repair.json").write_text(json.dumps(dict(repair, blocking=5)))
            (root/"good/seal").write_text(_seal(root/"good"))
            with self.assertRaises(ValueError):
                verify(root/"good")
            (root/"good/repair.json").write_text("{}")
            with self.assertRaises(ValueError):
                verify(root/"good")
            (root/"src/other.tsx").write_text("unlisted")
            obj["commit"] = obj["review"]["commit"] = commit("extra")
            self.assertIn("source_scope",run("blocked",1)["reasons"])
