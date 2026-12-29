import unittest
from unittest.mock import patch
from email.message import Message
from datetime import datetime, timezone, timedelta
from gsc_live import observe, watch

URL = "https://example.org/"


class Live(unittest.TestCase):
    def test_headers(self):
        for value in [
            '</json>; rel="alternate"; type="application/json"',
            "</en>; rel=alternate; hreflang=en",
            '</>; rel="nofollow canonical"',
        ]:
            headers = Message()
            headers["Link"] = value
            with patch(
                "gsc_live.request",
                return_value=(200, headers, "<link rel=canonical href=/>"),
            ):
                self.assertEqual(
                    observe(
                        dict(url=URL, indexable=True, canonical="https://EXAMPLE.ORG/")
                    ),
                    [],
                )

    def test_unavailable(self):
        now = datetime.now(timezone.utc)
        data = dict(
            commit="a" * 40,
            published_at=now.isoformat(),
            budget=1,
            pages=[dict(url=URL, indexable=True, canonical=None)],
        )
        with (
            patch.dict("os.environ", SERPWEFT_WATCH_HOSTS="example.org"),
            patch("gsc_live.observe", side_effect=[["title"], ["http_404"]]),
        ):
            data["previous"] = watch(data, now + timedelta(minutes=15))
            self.assertFalse(watch(data, now + timedelta(days=1))["resolved"])


class Bundle(unittest.TestCase):
    def test_decisions(self):
        import tempfile, json
        from pathlib import Path
        from test_v600 import clean_base
        from gsc_release import prepare, verify, strict_json

        for decision in ("hold", "reject"):
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "review"
                prepare(
                    dict(workspace=dict(clean_base(), publish=dict(decision=decision))),
                    path,
                )
                agent = json.loads((path / "agent.json").read_bytes())
                self.assertEqual(agent["next_step"], "stop")
                self.assertEqual(agent["allowed_actions"], ["inspect"])
                digest = verify(path)["manifest_sha256"]
                with patch.dict("os.environ", SERPWEFT_MANIFEST_SHA256=digest):
                    self.assertTrue(verify(path)["pinned"])
                with patch.dict("os.environ", SERPWEFT_MANIFEST_SHA256="0" * 64):
                    with self.assertRaises(ValueError):
                        verify(path)
        for raw in ('{"a":1,"a":2}', "[NaN]"):
            with self.assertRaises(ValueError):
                strict_json(raw)


class Incremental(unittest.TestCase):
    def test_no_read(self):
        from gsc_verify import ParseCache, scan
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            page = root / "index.html"
            page.write_text("<title>Example</title>")
            cache = ParseCache(root / "cache", True)
            first = scan(root, URL, cache=cache)
            cache.save()
            second = ParseCache(root / "cache", True)
            with patch.object(Path, "read_bytes", side_effect=AssertionError):
                self.assertEqual(scan(root, URL, cache=second), first)
            page.write_text("<meta name=robots content=noindex>")
            self.assertIn("noindex", scan(root, URL, cache=second)["index.html"])


class Monitor(unittest.TestCase):
    def test_redirect(self):
        row = dict(
            url=URL,
            max_redirects=1,
            expected_final=URL + "x",
            canonical=None,
            indexable=True,
        )
        with patch(
            "gsc_live.request",
            side_effect=[
                (301, {"Location": "/x"}, ""),
                (200, Message(), "<title>ok</title>"),
            ],
        ):
            self.assertEqual(observe(row), [])
        with patch(
            "gsc_live.request",
            return_value=(301, {"Location": "https://other.example/"}, ""),
        ) as get:
            self.assertEqual(observe(row), ["redirect_out_of_scope"])
            self.assertEqual(get.call_count, 1)

    def test_plan(self):
        import tempfile
        from pathlib import Path
        from gsc_live import watch_plan, notify_counts

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(
                "os.environ",
                SERPWEFT_WATCH_HOSTS="example.org",
                SERPWEFT_WEBHOOK="https://hooks.slack.com/services/example",
                SERPWEFT_NOTIFY="slack",
            ),
        ):
            p = Path(tmp) / "s.xml"
            p.write_text(
                "<urlset>"
                + "".join(f"<url><loc>{URL}{i}</loc></url>" for i in range(21))
                + "</urlset>"
            )
            plan = watch_plan(
                dict(
                    sitemap=p,
                    clicks={URL + "9": 40},
                    commit="a" * 40,
                    published_at="2026-01-01T00:00Z",
                )
            )
            self.assertEqual(plan["batches"][0]["pages"][0]["url"], URL + "9")
            self.assertEqual(len(plan["batches"]), 2)
            with patch("gsc_live.request", return_value=(200, {}, "")) as post:
                notify_counts(dict(new_alerts=["private"], resolved=[]))
                self.assertNotIn("private", str(post.call_args))


class RankReports(unittest.TestCase):
    def test_scope(self):
        from gsc_ops import run_competition
        from gsc_live import ENDPOINTS

        response = dict(
            provider="semrush",
            endpoint=ENDPOINTS["semrush"],
            database="us",
            target="https://other.org/",
            device="desktop",
            fetched_at="2026-01-01T12:00Z",
            result=[dict(url="https://other.org/", keyword="coffee", position=3)],
        )
        row = dict(device="desktop", response=response, authorized=True)
        data = dict(own_domain="example.org", reports=[row])
        self.assertIsNone(run_competition(data)["findings"][0]["search_volume"])
        data["reports"].append(dict(row, device="mobile"))
        with self.assertRaises(ValueError):
            run_competition(data)


class Geo(unittest.TestCase):
    def test_matched(self):
        from gsc_visibility import geo
        import json
        from pathlib import Path

        data = json.loads((Path(__file__).parent / "examples/geo.json").read_text())
        panel = geo(data)["panels"][0]
        self.assertEqual(panel["citation_delta_pp"], 50)
        self.assertNotIn("campaign", str(panel))
        data["observations"][2]["model"] = "other"
        self.assertEqual(geo(data)["panels"][0]["matched"], 1)
        data["observations"].append(data["observations"][0])
        with self.assertRaises(ValueError):
            geo(data)


class Outcomes(unittest.TestCase):
    def test_windows(self):
        import json
        from pathlib import Path
        from gsc_study import business_outcomes

        data = json.loads(
            (Path(__file__).parent / "examples/outcomes.json").read_text()
        )
        result = business_outcomes(data)
        self.assertEqual(result["metrics"]["revenue_minor"]["mean_difference"], 100)
        data["pages"].popitem()
        self.assertEqual(
            business_outcomes(data)["metrics"]["key_events"]["status"],
            "insufficient_data",
        )
        data["overlap"] = True
        with self.assertRaises(ValueError):
            business_outcomes(data)


class History(unittest.TestCase):
    def test_deployed(self):
        from gsc_workspace import _source_lessons

        row = dict(
            id="a",
            page_url=URL,
            kind="title",
            deployed_on="2026-01-01",
            outcome=dict(status="down", click_delta=-4, ctr_uncertain=False),
        )
        self.assertEqual(_source_lessons([row], {URL}, "title", 28)["declines"], ["a"])
        self.assertFalse(_source_lessons([row], {URL}, "content", 28)["measured"])
        other = dict(row, id="b", deployed_on="2026-01-02")
        self.assertEqual(
            _source_lessons([row, other], {URL}, "title", 7)["excluded"], 2
        )
        other.update(rollback_of="a", deployed_on="2026-06-01")
        self.assertEqual(
            _source_lessons([row, other], {URL}, "title", 7)["excluded"], 2
        )


class Multi(unittest.TestCase):
    def test_portfolio(self):
        import json
        from pathlib import Path
        from gsc_dashboard import dashboard

        p = json.loads(
            (Path(__file__).parent / "examples/portfolio-dashboard.json").read_text()
        )
        html = dashboard(p)
        self.assertEqual(html.count("<article "), 2)
        self.assertNotIn("script-src 'unsafe-inline'", html)
        p["projects"] *= 2
        with self.assertRaises(ValueError):
            dashboard(p)

class Integrated(unittest.TestCase):
    def test_scope_and_hold(self):
        import tempfile,json
        from pathlib import Path
        from gsc_release import prepare,verify
        from gsc_dashboard import dashboard
        data=json.loads((Path(__file__).parent/"examples/dashboard.json").read_text())
        self.assertIn("Matched prompt observations",dashboard(data))
        data["workspace"]["publish"]["decision"]="hold"
        with tempfile.TemporaryDirectory() as folder:
            bundle=Path(folder)/"trial"
            prepare(data,bundle)
            self.assertEqual(verify(bundle)["decision"],"hold")
            agent=json.loads((bundle/"agent.json").read_bytes())
            self.assertEqual(agent["next_step"],"stop")
            self.assertTrue(agent["content_advice"])
        data["analysis"]["geo"]["domain"]="another.example"
        with self.assertRaises(ValueError):
            dashboard(data)
