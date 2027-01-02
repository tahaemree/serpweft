import unittest
from test_v600 import clean_base
from gsc_workspace import workspace


class Evidence(unittest.TestCase):
    def test_required(self):
        data = clean_base()
        data["required_evidence"] = ["routes", "traffic"]
        self.assertIn("required_routes", workspace(data)["publish"]["blockers"])
        data["review"]["evidence"]["render_observed"] = -1
        with self.assertRaises(ValueError):
            workspace(data)

    def test_unmapped(self):
        data = clean_base()
        row = dict(file="other.html", code="noindex", level="warning")
        data["review"]["regressions"] = [row]
        self.assertEqual(workspace(data)["unmapped"], [row])
        row["level"] = "bogus"
        with self.assertRaises(ValueError):
            workspace(data)


class Indexing(unittest.TestCase):
    def test_refresh_and_dates(self):
        from gsc_page import inspect_markup, expiration

        for seconds, code in [(0, "instant"), (4, "review")]:
            result, _ = inspect_markup(
                "https://example.org/",
                f'<meta http-equiv=Refresh content="{seconds};url=/next">',
            )
            self.assertIn(
                "meta_refresh_" + code, [x["code"] for x in result["findings"]]
            )
        self.assertEqual(
            expiration("unavailable_after: 1 Jan 2020 00:00:00 GMT"),
            "unavailable_after_expired",
        )
        self.assertIsNone(expiration("unavailable_after: 2099-01-01"))
        self.assertEqual(
            expiration("unavailable_after: invalid"), "unavailable_after_invalid"
        )


class Impact(unittest.TestCase):
    def test_change(self):
        from test_v600 import FIXTURE
        import json

        data = json.loads(FIXTURE.read_text())
        data["changed_files"] = ["src/guides/template.tsx"] * 2 + ["other.tsx"]
        summary = workspace(data)["change_impact"]
        self.assertEqual(summary["unmapped_files"], ["other.tsx"])
        self.assertGreaterEqual(summary["matched_clicks"], 120)
        self.assertEqual(summary["affected_pages"], len(set(summary["sample"])))
        data["changed_files"] = ["../outside"]
        with self.assertRaises(ValueError):
            workspace(data)


class Watch(unittest.TestCase):
    def test_watch(self):
        import os
        from unittest.mock import patch
        from datetime import datetime, timezone, timedelta
        from gsc_live import watch

        now = datetime.now(timezone.utc)
        data = dict(
            commit="b" * 40,
            published_at=now.isoformat(),
            budget=1,
            pages=[dict(url="https://example.org/", canonical=None, indexable=True)],
        )
        with (
            patch.dict(os.environ, SERPWEFT_WATCH_HOSTS="example.org"),
            patch("gsc_live.request", return_value=(503, {}, "")) as req,
        ):
            self.assertEqual(watch(data, now)["requests"], 0)
            data["previous"] = watch(data, now + timedelta(minutes=16))
            self.assertEqual(data["previous"]["new_alerts"], ["0:http_503"])
            self.assertFalse(watch(data, now + timedelta(days=1))["new_alerts"])
            self.assertEqual(req.call_count, 2)
            data["pages"][0]["url"] = "https://other.example/"
            with self.assertRaises(ValueError):
                watch(data, now)


class Providers(unittest.TestCase):
    def test_consent(self):
        from gsc_live import provider, ENDPOINTS
        from unittest.mock import patch
        import os

        from tempfile import TemporaryDirectory
        from pathlib import Path
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name, endpoint in ENDPOINTS.items():
            data = dict(
                provider=name,
                target="https://example.org/",
                as_of="2026-01-01",
                estimated_cents=10,
                budget_cents=20,
            )
            response = (
                "q;p;url\nsale;1;https://example.org/"
                if name == "semrush"
                else '{"status_code":20000,"lighthouseResult":{}}'
            )
            if name == "ahrefs_backlinks":
                response = '{"metrics":{"live":5,"live_refdomains":2}}'
            if name == "dataforseo_backlinks":
                response = ('{"status_code":20000,"tasks":[{"status_code":20000,"result":'
                            '[{"target":"example.org","backlinks":5,"referring_domains":2}]}]}')
            with patch("gsc_live.request", return_value=(200, {}, response)) as get:
                digest = provider(data)["approval"]
                data["execute"] = True
                with self.assertRaises(ValueError):
                    provider(data)
                get.assert_not_called()
                with patch.dict(
                    os.environ,
                    {
                        "SERPWEFT_APPROVE": digest,
                        "SERPWEFT_LEDGER": str(Path(tmp.name)/"ledger.db"),
                        "SERPWEFT_DAILY_CENTS":"100",
                        "SERPWEFT_MONTHLY_CENTS":"100",
                        "SERPWEFT_" + name.removesuffix("_backlinks").upper() + "_KEY": "PRIVATE",
                    },
                ):
                    self.assertNotIn("PRIVATE", str(provider(data)))
                    self.assertTrue(get.call_args.args[0].startswith(endpoint))
                    data["estimated_cents"] = 11
                    with self.assertRaises(ValueError):
                        provider(data)
                self.assertEqual(get.call_count, 1)

class Network(unittest.TestCase):
    def test_suggestions(self):
        from gsc_ops import network
        a="https://example.org/"
        b=a+"b"
        rows=[dict(keys=[q,u],impressions=5) for q in ["coffee","tea"] for u in [a,b]]
        data=dict(graph={a:{"targets":[]},b:{"targets":[]}},site_url=a,start=a,target=b,rows=rows,competitor_queries=["Coffee","milk"])
        self.assertEqual(network(data)["suggestions"][0]["source"],a)
        self.assertEqual(network(data)["potential_gaps"],["milk"])
        data["graph"][a]["targets"]=[b]
        self.assertFalse(network(data)["suggestions"])
        self.assertEqual(network(data)["unreached"],0)

class Learning(unittest.TestCase):
    def test_confounded(self):
        from gsc_experiments import lessons
        page="https://example.org/product/1"
        site="sc-domain:example.org"
        rows=[dict(id=str(i),kind="title",page_url=page,site_url=site,deployed_on="2025-"+month+"-01")
              for i,month in enumerate(["01","01","03","05"])]
        rows[3]["rollback_of"]="old"
        obs={"2":dict(status="down",click_delta=-4,ctr_uncertain=True,page_minus_rest_pp=2)}
        report=lessons(site,page,"title",28,rows,obs)
        self.assertEqual(report["excluded"]["overlap"],2)
        self.assertEqual(report["excluded"]["rollback"],1)
        self.assertEqual(report["median_click_delta"],-4)
        self.assertEqual(report["median_page_minus_rest_pp"],2)
        self.assertEqual(report["prior_declines"],["2"])

class Dashboard(unittest.TestCase):
    def test_private(self):
        import json
        from pathlib import Path
        from gsc_dashboard import dashboard
        data=json.loads((Path(__file__).parent/"examples/dashboard.json").read_text())
        data["keywords"]["rows"][0]["query"]="<script>untrusted()</script>"
        html=dashboard(data)
        self.assertNotIn("<script>untrusted",html)
        self.assertIn("default-src 'none'",html)
        self.assertIn("&lt;script&gt;",html)
        data["trend"]["client"]="another"
        with self.assertRaises(ValueError):
            dashboard(data)

class Pilot(unittest.TestCase):
    def test_labels(self):
        from gsc_ops import pilot
        row=dict(project="docs",pr="42",seconds=2,labels=[dict(id=str(i),verdict=v) for i,v in enumerate(["confirmed","intentional","missed"])])
        result=pilot(dict(reviews=[row]))
        self.assertEqual(result["precision"],0.5)
        self.assertEqual(result["recall"],0.5)
        self.assertIsNone(result["followup_share"])
        with self.assertRaises(ValueError):
            pilot(dict(reviews=[row,row]))

    def test_replay(self):
        from scripts.pilot_replay import replay
        from tempfile import TemporaryDirectory
        from pathlib import Path
        import hashlib
        with TemporaryDirectory() as temp:
            body=b"<title>A</title>"
            key=hashlib.sha256(body).hexdigest()
            (Path(temp)/key).write_bytes(body)
            result=replay(Path(temp),[dict(repo="test",pr=1,old_sha=key,new_sha=key)])
            self.assertEqual(result["counts"]["detected"],2)
