import unittest
from email.message import Message

from gsc_live import observe


class ResponseIdentity(unittest.TestCase):
    def test_blocked(self):
        row = dict(url="https://example.org/", indexable=True, canonical=None)
        def probe(title):
            return observe(row, fetch=lambda _: (200, Message(),
                f'<title>{title}</title><meta name="robots" content="noindex">'))
        for title in ("Unsupported client – Canva", "Your request has been blocked. Try again"):
            self.assertEqual(probe(title), ["unobserved", "suspected_interstitial"])
        self.assertEqual(probe("How to build a captcha"), ["index_intent"])
        row["required_text"] = "Products"
        self.assertIn("unobserved", probe("Login"))
        self.assertEqual(probe("PRODUCTS"), ["index_intent"])

class HeadScope(unittest.TestCase):
    def test_implicit(self):
        from gsc_page import inspect_markup
        link = '<link rel="canonical" href="/">'
        for prefix, expected in [("<div>", 0), ("text", 0), ("<title>OK</title>", 1),
                                 ("<template><div></div></template>", 1),
                                 ("<noscript><img></noscript>", 1)]:
            report, _ = inspect_markup("https://example.org/", "<head>"+prefix+link)
            self.assertEqual(report["counts"]["canonical"], expected)
            self.assertEqual(any(x["code"]=="canonical_noscript_review"
                                 for x in report["findings"]), "noscript" in prefix)

class LargePage(unittest.TestCase):
    def test_bound_summary(self):
        from gsc_evidence import page_summary, unpack
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as folder:
            path = Path(folder)/"index.html"
            path.write_text("<title>Private</title>" + "x"*500001)
            url = "https://example.org/"
            data = page_summary(dict(page_url=url,path=path))
            self.assertNotIn("Private", str(data))
            self.assertEqual(unpack(data["summary"],data["summary_sha256"],url)["counts"]["titles"],1)
            with self.assertRaises(ValueError):
                unpack(data["summary"],data["summary_sha256"],url+"x")
            data["summary"]["counts"]["titles"]=0
            with self.assertRaises(ValueError):
                unpack(data["summary"],data["summary_sha256"],url)

class Devices(unittest.TestCase):
    def test_device_deltas(self):
        from unittest.mock import patch
        from gsc_evidence import devices
        def capture(origin,paths,device,scripting,**kw):
            body = "<title>"+(device if scripting else "source")+"</title>"
            return {"/":{"html":body}}, {"pages":[dict(path="/",final_path="/",status=200,
                state="captured",timing={"early_vs_late":{"seo_changed":False}},first_html_vs_dom={"first_html_sha256":"a"*64})]}
        with patch("gsc_capture.capture_pages", capture):
            d=devices(dict(commit="a"*40,origin="http://127.0.0.1:8000",paths=["/","/gone"]))
            self.assertEqual(d["blocking"],1)
            self.assertIn("title",d["pages"][0]["device_diff"]["changed_fields"])
            self.assertEqual(len(d["pages"][1]["missing"]),4)

class Inventory(unittest.TestCase):
    def test_resume(self):
        from gsc_evidence import inventory
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as folder:
            root = Path(folder)/"dist"
            root.mkdir()
            for name in ("a.html","b.html"):
                (root/name).write_text("<title>example</title>")
            data = dict(root=root,state=root.parent/"state.db",base="https://example.org/",
                        commit="c"*40,batch=1)
            self.assertFalse(inventory(data)["complete"])
            self.assertTrue(inventory(data)["complete"])
            self.assertEqual(inventory(data)["batch"],[])
            (root/"a.html").write_text("changed")
            with self.assertRaises(ValueError):
                inventory(data)

class Repair(unittest.TestCase):
    def test_provenance(self):
        from gsc_release import prepare, verify
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        import json, os
        d=json.loads(Path("examples/dashboard.json").read_text(encoding="utf8"))
        d["workspace"]["required_evidence"]=["devices"]
        with TemporaryDirectory() as folder:
            path=Path(folder)/"proof"
            prepare(d,path)
            plan=json.loads((path/"plan.json").read_bytes())
            self.assertIn("required_devices",plan["publish"]["blockers"])
            key=Ed25519PrivateKey.generate()
            with patch.dict(os.environ,SERPWEFT_VERIFY_KEY=key.public_key().public_bytes_raw().hex(),
                            SERPWEFT_SIGNATURE=key.sign((path/"manifest.json").read_bytes()).hex()):
                self.assertTrue(verify(path)["signed"])
                os.environ["SERPWEFT_SIGNATURE"]="00"*64
                with self.assertRaises(ValueError):
                    verify(path)

class Reconcile(unittest.TestCase):
    def test_join(self):
        import json
        from pathlib import Path
        from gsc_competition import reconcile
        data=json.loads(Path("examples/reconcile.json").read_bytes())
        row=reconcile(data)["pages"][0]
        self.assertEqual(row["disagreements"],["kahve"])
        self.assertEqual(row["status"],"review")
        for key,value in [("device","desktop"),("country","uk"),("authorized",False),("as_of","2026-04-21")]:
            old=data["exports"][1][key]
            data["exports"][1][key]=value
            with self.assertRaises(ValueError):
                reconcile(data)
            data["exports"][1][key]=old

class Language(unittest.TestCase):
    def test_turkish(self):
        import json
        from pathlib import Path
        from gsc_verify import content_map
        d=json.loads(Path("examples/content-map.json").read_bytes())
        a,b=content_map(d)["pages"]
        self.assertEqual(a["missing_names"],[])
        self.assertEqual(b["link_candidate"],a["url"])
        self.assertEqual(b["missing"],["fiyat"])
        d["pages"][1].update(intentional=True,text="İzmirli")
        b=content_map(d)["pages"][1]
        self.assertIsNone(b["link_candidate"])
        self.assertEqual(b["missing_names"],["İzmir"])

class History(unittest.TestCase):
    def test_missing(self):
        import json
        from pathlib import Path
        from gsc_visibility import geo_history
        data=json.loads(Path("examples/geo-history.json").read_bytes())
        report=geo_history(data)
        self.assertEqual(report["expected"],6)
        self.assertEqual(report["gaps"][0]["missing"],["2026-03-01"])
        self.assertEqual(report["windows"][1]["panels"][0]["lost_pages"],["https://example.org/coffee"])
        data["observations"][-1]["model"]="another"
        self.assertEqual(geo_history(data)["windows"][1]["status"],"insufficient_data")

class Incidents(unittest.TestCase):
    def test_missing_is_not_resolved(self):
        from gsc_live import incident_history
        row=dict(url="https://example.org/",indexable=True,canonical=None,
                 schema_types=["Product"],alternates={"tr":"https://example.org/"})
        self.assertEqual(observe(row,fetch=lambda _: (200,Message(),"<title>Test</title>")),
                         ["hreflang","structured_data"])
        def report(i,status):
            return dict(published_at="2026-01-01T00:00:00+00:00",minute=i,targets=["x"],
                        commit=str(i),states=[dict(observed_at=i,status=status,
                        issues=["hreflang"] if status=="drift_detected" else [])])
        reports=[report(1,"drift_detected"),report(2,"unreachable"),report(3,"drift_detected")]
        self.assertEqual(incident_history(dict(reports=reports))["unresolved"],1)
        event=incident_history(dict(reports=reports+[report(4,"verified")]))["events"][0]
        self.assertEqual(event["resolved_on"],"4")
        self.assertEqual(event["commits"],["1","3"])

class Clusters(unittest.TestCase):
    def test_units(self):
        import json
        from pathlib import Path
        from gsc_study import business_outcomes
        d=json.loads(Path("examples/outcomes.json").read_bytes())
        pairs=d["study"]["pairs"]
        from gsc_study import build_study
        def register(mapping):
            params = {k:v for k,v in d["study"].items() if k not in ("digest","schema","registered_on")}
            params["clusters"] = mapping
            d["study"] = build_study(params, registered_on=d["study"]["registered_on"])
            d["study_digest"] = d["study"]["digest"]
        register({u:"one" for pair in pairs for u in pair})
        result=business_outcomes(d)["metrics"]["revenue_minor"]
        self.assertEqual(result["units"],1)
        self.assertIsNone(result["bootstrap95"])
        register({u:str(i) for i,pair in enumerate(pairs) for u in pair})
        d["clusters"]=dict(d["study"]["clusters"])
        grouped=business_outcomes(d)["metrics"]["key_events"]
        self.assertEqual(grouped["units"],5)
        self.assertIsNotNone(grouped["bootstrap95"])
        d["clusters"][pairs[0][0]]="other"
        with self.assertRaises(ValueError):
            business_outcomes(d)

class Field(unittest.TestCase):
    def test_coverage(self):
        from gsc_ops import pilot
        rows=[dict(project=str(i%5),pr=str(i),reviewer="owner",production=True,
                   followup="measured",seconds=3,labels=[dict(id=str(j),rule="title",verdict="confirmed")
                                                       for j in range(5)]) for i in range(100)]
        self.assertEqual(pilot(dict(reviews=rows))["field"]["readiness"],"review_candidate")
        rows[-1]["labels"][0]["verdict"]="missed"
        self.assertEqual(pilot(dict(reviews=rows))["field"]["readiness"],"hold")
        rows[-1]["production"]=False
        self.assertEqual(pilot(dict(reviews=rows))["field"]["labels"],495)

class Workflow(unittest.IsolatedAsyncioTestCase):
    async def test_summary_tool(self):
        import json
        from test_gsc_server import _load_module
        from gsc_evidence import digest
        tool=_load_module()
        url="https://example.com/"
        s=dict(schema="page/1",page_url=url,counts={"titles":1},codes={},sha256="a"*64)
        raw="page-summary:"+digest(s)+":"+json.dumps(s)
        result=await tool.audit_page_html("sc-domain:example.com",url,raw)
        self.assertEqual(result["counts"]["titles"],1)
        self.assertTrue((await tool.audit_page_html("sc-domain:example.com",url,raw+"x")).is_error)

    def test_integrated(self):
        from gsc_release import prepare, verify
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        import json,os
        data=json.loads(Path("examples/dashboard.json").read_bytes())
        with TemporaryDirectory() as folder:
            dest=Path(folder)/"review"
            self.assertEqual(prepare(data,dest)["schema"],"serpweft-release/4")
            for label in ("Content coverage","Citation changes","Ranking and crawl conflicts","Repairs"):
                self.assertIn(label,(dest/"report.html").read_text(encoding="utf8"))
            with patch.dict(os.environ,SERPWEFT_EXPECT_COMMIT="a"*40):
                with self.assertRaises(ValueError):
                    verify(dest)
