import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest


class InventoryIntegrity(unittest.TestCase):
    def test_hole_and_same_size_edit(self):
        from gsc_evidence import inventory
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/"dist"
            root.mkdir()
            for name in "abc":
                (root/f"{name}.html").write_bytes(b"<title>A</title>")
            config = dict(root=root,state=root.parent/"db",base="https://example.org/",commit="a"*40)
            self.assertTrue(inventory(config)["complete"])
            db = sqlite3.connect(config["state"])
            with db:
                db.execute("DELETE FROM inventory_pages WHERE url LIKE '%/b.html'")
            db.close()
            result = inventory(config)
            self.assertEqual([e["summary"]["page_url"] for e in result["batch"]],["https://example.org/b.html"])
            file = root/"a.html"
            stat = file.stat()
            file.write_bytes(b"<title>B</title>")
            os.utime(file,ns=(stat.st_atime_ns,stat.st_mtime_ns))
            with self.assertRaises(ValueError):
                inventory(config)

class Screens(unittest.TestCase):
    def test_multilingual(self):
        from gsc_live import observe
        from email.message import Message
        def check(title):
            body=f'<title>{title}</title><meta name="robots" content="noindex"><form></form>'
            return observe(dict(url="https://example.org/",indexable=True,canonical=None),
                           fetch=lambda u:(200,Message(),body))
        for title in ("Please verify you are a human","Verify you are human","Erişim engellendi",
                      "ERİŞİM ENGELLENDİ","Accès refusé","Giriş yap"):
            self.assertIn("unobserved",check(title))
        for title in ("Access denied errors in Python","How to log in","Erişim engellendi hatası"):
            self.assertEqual(check(title),["index_intent"])

class Gate(unittest.TestCase):
    def test_boundaries(self):
        from gsc_ops import cohort
        for v in (109,110,111):
            report=cohort(dict(commit="a"*40,days=28,pairs=[["a","b"]],pages=dict(a=[100,v,125],b=[100,100,100]),overlap=False))
            self.assertEqual(report["excluded_pairs"], int(v>110))

    def test_cluster_override(self):
        from gsc_study import business_outcomes
        d=json.loads(Path("examples/outcomes.json").read_bytes())
        d["clusters"]={u:"one" for u in d["pages"]}
        with self.assertRaises(ValueError):
            business_outcomes(d)

    def test_strict(self):
        from gsc_release import prepare, verify
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as t:
            dest=Path(t)/"proof"
            prepare(json.loads(Path("examples/dashboard.json").read_bytes()),dest)
            r=verify(dest)
            with patch.dict(os.environ,SERPWEFT_STRICT_CI="1",SERPWEFT_EXPECT_COMMIT=r["commit"]):
                with self.assertRaises(ValueError):
                    verify(dest)
                os.environ["SERPWEFT_MANIFEST_SHA256"]=r["manifest_sha256"]
                self.assertTrue(verify(dest)["pinned"])

class Render(unittest.TestCase):
    def test_language_and_targets(self):
        from gsc_capture import compare_first_html_vs_dom
        base='<html lang="en"><head><link rel="alternate" hreflang="en" href="/en"></head><body><a href="/a">Docs</a>'
        new=base.replace('"en"', '"tr"').replace('/a"', '/b"')
        diff=compare_first_html_vs_dom("https://example.org/",base,new)
        self.assertTrue({"lang","link_targets","hreflang"} <= set(diff["changed_fields"]))
        self.assertFalse(compare_first_html_vs_dom("https://example.org/",base,base)["seo_changed"])

class Crawl(unittest.TestCase):
    def test_limit_and_graph(self):
        from unittest.mock import patch
        from email.message import Message
        from gsc_live import crawl
        base="https://example.org/"
        def fetch(url):
            response=Message()
            response["Content-Type"]="text/html"
            if url.endswith("robots.txt"):
                return 200,response,"User-agent: SerpWeft\nDisallow: /private"
            if url==base:
                return 200,response,"".join(f'<a href="{u}">go</a>' for u in
                    ("/a","/private","/z","https://other.example/"))
            if url==base+"a":
                return 404,response,""
            if url==base+"z":
                return 429,response,""
            raise AssertionError(url)
        d=dict(authorized=True,host="example.org",budget=5,seeds=[base])
        with patch.dict(os.environ,SERPWEFT_WATCH_HOSTS="example.org"),patch("time.sleep"),patch("gsc_live.request",fetch):
            r=crawl(d)
            self.assertEqual(r["stop"],"backoff")
            self.assertEqual(r["requests"],4)
            self.assertEqual(r["broken"],[(base,base+"a")])
            self.assertEqual(r["pages"][base+"private"]["state"],"disallowed")
            with self.assertRaises(ValueError):
                crawl(dict(d,seeds=["https://other.example/"]))

class PullRequest(unittest.TestCase):
    def test_hidden_shared(self):
        from review import render_summary
        findings=[dict(file=f"{i}.html",code="noindex",level="error",source="private.ts") for i in range(2)]
        summary=render_summary(dict(regressions=findings))
        self.assertIn("Largest observed group · 2 pages",summary)
        self.assertNotIn("private.ts",summary)

class RepairScope(unittest.TestCase):
    def test_scope(self):
        from test_v600 import clean_base
        from gsc_workspace import repair_check
        a,b=clean_base(),clean_base()
        b["commit"]=b["review"]["commit"]="e"*40
        for x in (a,b):
            x["review"].update(baseline="f"*40,after_pages=2)
        data=dict(before=a,after=b,baseline="f"*40,authorized_sources=[])
        report=repair_check(data)
        self.assertEqual(report["next_step"],"stop")
        self.assertIn("source_scope",report["reasons"])
        self.assertIn("required_devices",report["reasons"])
        self.assertFalse(report["auto_publish"])
        b["review"]["baseline"]="a"*40
        with self.assertRaises(ValueError):
            repair_check(data)

class Inflections(unittest.TestCase):
    def test_queries(self):
        from gsc_verify import content_map
        def missing(query,text,locale="tr",protected=None):
            data=dict(host="example.org",locale=locale,protected=protected or [],
                      pages=[dict(url="https://example.org/",query=query,text=text)])
            return content_map(data)["pages"][0]["missing"]
        for text in ["kahve fiyatları","kahvenin fiyatı","kahve fiyatlarını",
                     "kahve fiyatlarından","kahve fiyatlarıyla"]:
            self.assertEqual(missing("kahve fiyat",text),[],text)
        self.assertEqual(missing("coffee cup","coffee cups","en"),[])
        self.assertEqual(missing("kitap","kitaplık"),["kitap"])
        self.assertEqual(missing("Atlas","Atla",protected=["Atlas"]),["atlas"])

class Providers(unittest.TestCase):
    def test_check(self):
        from gsc_live import provider_check
        batch=json.loads(Path("examples/provider-check.json").read_text())
        row=batch["responses"][0]
        batch["responses"].extend([row, dict(row,result={}),dict(row,endpoint="secret"),
            dict(row,fetched_at="2025-01-01T12:00:00Z"),dict(row,fetched_at="2027-01-01T12:00:00Z")])
        result=provider_check(batch)
        self.assertEqual([r["status"] for r in result["checks"]],
                         ["observed","duplicate","unmapped","invalid","stale","future"])
        self.assertEqual(result["blocking"],5)
        self.assertNotIn("secret",str(result))
        self.assertNotIn("example.org",str(result))

class Schedule(unittest.TestCase):
    def test_missing_and_comparison(self):
        from gsc_visibility import geo_track
        data=json.loads(Path("examples/geo-track.json").read_text())
        result=geo_track(data)
        self.assertEqual(result["missing"],0)
        self.assertEqual(result["competitors"][0]["windows"][0]["panels"][0]["citation_delta_pp"],100)
        data["observations"]=data["observations"][3:]
        result=geo_track(data)
        self.assertEqual((result["missing"],len(result["gaps"])),(3,2))
        data["schedule"].pop()
        with self.assertRaises(ValueError):
            geo_track(data)

class Memory(unittest.TestCase):
    def test_replicated(self):
        from gsc_workspace import _source_lessons
        rows=[dict(id=str(i),page_url=str(i),kind="title",deployed_on="2026-01-01",
              commit=str(i)*40,outcome=dict(status="up",click_delta=5,ctr_uncertain=False)) for i in range(3)]
        def learn():
            return _source_lessons(rows,{"0","1","2"},"title",28)
        self.assertEqual(learn()["recommendation"],"insufficient_evidence")
        rows[1]["deployed_on"]="2026-04-01"
        rows[2]["deployed_on"]="2026-07-01"
        self.assertEqual(learn()["recommendation"],"test_in_controlled_cohort")
        rows[1]["outcome"]["ctr_uncertain"]=True
        self.assertEqual(learn()["exclusion_reasons"]["uncertain"],1)
        rows[0]["outcome"].update(status="down",click_delta=-5)
        self.assertEqual(learn()["recommendation"],"review_declines")

class Starter(unittest.TestCase):
    def test_private_example(self):
        import subprocess, sys
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"starter"
            cmd=[sys.executable,"-m","gsc_server","init",str(path)]
            report=json.loads(subprocess.check_output(cmd))
            self.assertEqual(report["requests"],0)
            self.assertIn("Fictional example",(path/"index.html").read_text(encoding="utf8"))
            (path/"index.html").write_text("keep")
            self.assertEqual(subprocess.run(cmd,capture_output=True).returncode,2)
            self.assertEqual((path/"index.html").read_text(),"keep")

class ReleaseCandidate(unittest.TestCase):
    def test_repair(self):
        from gsc_workspace import repair_check
        data=json.loads(Path("examples/repair-check.json").read_text())
        check=repair_check(data)
        self.assertEqual(check["reasons"],[])
        self.assertEqual(check["next_step"],"human_review")
        self.assertFalse(check["auto_publish"])
        data["after"]["review"]["profile"]="balanced"
        self.assertIn("profile_changed",repair_check(data)["reasons"])
        data["before"]["review"]["regressions"].append(
            dict(level="warning",file="other.html",code="long_title",url="https://example.org/other"))
        self.assertIn("unverified_source",repair_check(data)["reasons"])
