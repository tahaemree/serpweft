import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from test_agent import SITE, PAGE, FRESH
from test_gsc_server import _load_module, _routed_service
import gsc_experiments as exp
import gsc_verify as verify
import gsc_opportunities as opps


class SerpWeftTests(unittest.IsolatedAsyncioTestCase):
    async def test_net_evidence_and_display_limit(self):
        m = _load_module()

        def route(b):
            old = b["startDate"] == "2026-05-04"
            if b.get("dimensions"):
                return {
                    "rows": [
                        dict(
                            keys=[str(i)],
                            clicks=c,
                            impressions=500 + i,
                            position=3,
                            ctr=c / 500,
                        )
                        for i, c in enumerate([80, 20, 60, 40] if old else [20, 80, 60])
                    ]
                }
            return {"rows": [dict(clicks=300 if old else 200, impressions=2500)]}

        with patch.object(
            m, "get_gsc_service", return_value=_routed_service(route, FRESH)
        ) as service:
            self.assertTrue(
                (
                    await m.compare_search_periods(
                        SITE,
                        "2026-06-01",
                        "2026-06-28",
                        "2026-05-04",
                        "2026-05-31",
                        limit=-1,
                    )
                ).is_error
            )
            service.assert_not_called()
            p = await m.plan_page_fix(SITE, PAGE)
            self.assertEqual(p["net_matched_loss_share"], 0)
            self.assertEqual(p["confidence"], "low")
            a = json.loads(
                await m.get_advanced_search_analytics(
                    SITE, sort_by="impressions", return_limit=1
                )
            )
            self.assertEqual(len(a["rows"]), 1)
            self.assertTrue(a["pagination"]["display_truncated"])
            self.assertEqual(a["rows"][0]["impressions"], 502)

    def test_distinct_tasks(self):
        rows = [
            dict(
                keys=[f"q{i}", f"p{i % 50}"], clicks=i % 50, impressions=500, position=5
            )
            for i in range(1000)
        ]
        self.assertEqual(len(opps.backlog([[], [], []], [[], rows], 10, False)), 10)

    def test_unicode_and_weights(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "ürün"
            folder.mkdir()
            (folder / "index.html").write_text("<title>A</title>")
            (root / "index.html").write_text("<title>B</title>")
            xml = root / "map.xml"
            xml.write_text(
                f"<urlset><url><loc>{PAGE}ürün/</loc></url><url><loc>{PAGE}%C3%BCr%C3%BCn/</loc></url></urlset>",
                encoding="utf8",
            )
            cache = {}
            a = verify.scan(root, PAGE, cache=cache)
            self.assertEqual(
                [x["code"] for x in verify.sitemap_issues(xml, a, PAGE)],
                ["sitemap_duplicate_loc"],
            )
            (root / "index.html").write_text("<title>New</title>")
            with patch.object(
                verify, "inspect_markup", wraps=verify.inspect_markup
            ) as parse:
                b = verify.scan(root, PAGE, cache=cache)
                self.assertEqual(parse.call_count, 1)
            self.assertEqual(
                verify.impact(a, b, {"index.html": 9, "ürün/index.html": 1})[
                    "at_risk_share"
                ],
                0.9,
            )

    async def test_history_precedence(self):
        m = _load_module()
        w = dict(start="x", end="y", totals={}, visible_click_share=1)
        plan = dict(
            confidence="high",
            evidence_limits=[],
            matched_queries=3,
            explained_loss_share=1,
            previous=w,
            current=w,
            device_mix_pp=-1.5,
        )
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, {"GSC_EXPERIMENTS_DIR": tmp}),
            patch.object(m, "plan_page_fix", return_value=plan),
        ):
            exp.save("original", SITE, PAGE, "2026-01-01", "title", "ctr")
            record = exp.load("original", SITE)
            exp.snapshot(
                record, 7, {"status": "complete", "after_minus_before": {"clicks": -42}}
            )
            for i in range(10):
                exp.save(
                    "next" + str(i), SITE, PAGE + str(i), "2026-01-02", "title", "ctr"
                )
            exp.save("other", SITE, PAGE, "2026-01-02", "template")
            self.assertEqual(exp.overlaps(record, 7), ["other"])
            a = await m.preview_seo_change(SITE, PAGE, "title", history_days=7)
            self.assertEqual(a["history"]["prior_declines"], ["original"])
            self.assertEqual(a["evidence"]["device_mix_pp"], -1.5)

    async def test_schema_and_budget(self):
        m = _load_module({"GSC_MAX_SESSION_CALLS": "1"})
        self.assertGreaterEqual(
            sum(
                bool(t.output_schema.get("properties")) for t in await m.mcp.list_tools()
            ),
            5,
        )
        r = MagicMock()
        await m._execute(r)
        with self.assertRaises(m.gsc_auth.AuthError):
            await m._execute(r)
        r.execute.assert_called_once()

    async def test_optional_ai_and_trend(self):
        m = _load_module()

        def route(body):
            end = body["endDate"]
            if body.get("scope") == "generativeAi":
                return {"rows": [{"impressions": 100 if end == "2026-07-03" else 400}]}
            if body.get("dimensions") == ["query"]:
                return {"rows": []}
            return {
                "rows": [
                    {
                        "impressions": 1000,
                        "clicks": {
                            "2026-06-13": 140,
                            "2026-06-20": 120,
                            "2026-06-28": 100,
                        }.get(end, 100),
                    }
                ]
            }

        with patch.object(
            m,
            "get_gsc_service",
            return_value=_routed_service(
                route, {"metadata": {"firstIncompleteDate": "2026-08-01"}}
            ),
        ):
            p = await m.plan_page_fix(SITE, PAGE, include_ai=True)
            self.assertIn("ai_share_shift", p["evidence_limits"])
            change = await m.measure_page_change(
                SITE, PAGE, "2026-06-21", 7, pre_trend=True
            )
            self.assertTrue(change["pre_existing_trend"])
