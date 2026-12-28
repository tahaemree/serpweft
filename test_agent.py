"""Offline regression tests with deterministic page and Search Console fixtures."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import gsc_verify
from test_gsc_server import _load_module, _routed_service, _bodies

SITE = "sc-domain:example.com"
PAGE = "https://example.com/blog/"
FRESH = {"metadata": {"firstIncompleteDate": "2026-06-29"}}
PUBLIC = """<title>Blog</title><meta name=description content="A public description">
<link rel=canonical href="/blog/"><h1><span>Blog</span></h1>
<img alt=""><script type="application/ld+json">{"@type":"Blog"}</script>"""


class TestAgent(unittest.IsolatedAsyncioTestCase):
    async def test_evidence_uses_exact_filter_and_real_totals(self):
        mod = _load_module()

        def route(body):
            self.assertEqual(
                body["dimensionFilterGroups"][0]["filters"],
                [{"dimension": "page", "operator": "equals", "expression": PAGE}],
            )
            self.assertEqual(body["dataState"], "final")
            if "dimensions" not in body:
                return {"rows": [{"clicks": 100, "impressions": 400}]}
            old = body["startDate"] == "2026-05-04"
            return {
                "rows": [
                    {"keys": ["a"], "clicks": 40 if old else 20, "impressions": 100},
                    {"keys": ["b" if old else "c"], "clicks": 10, "impressions": 80},
                ]
            }

        api = _routed_service(route, FRESH)
        with patch.object(mod, "get_gsc_service", return_value=api):
            report = await mod.plan_page_fix(SITE, PAGE)
        self.assertEqual(report["current"]["start"], "2026-06-01")
        self.assertEqual(report["current"]["visible_click_share"], 0.3)
        self.assertEqual(report["unmatched_previous"], 1)
        self.assertEqual(report["matched_queries"], 1)
        self.assertEqual([r["lost_clicks"] for r in report["top_losses"]], [20])

    async def test_waits_for_complete_dates_without_requesting_windows(self):
        mod = _load_module()
        api = _routed_service(lambda body: self.fail("Premature request"), FRESH)
        with patch.object(mod, "get_gsc_service", return_value=api):
            result = await mod.measure_page_change(SITE, PAGE, "2026-06-22", 7)
        self.assertEqual(
            result,
            {
                "status": "pending",
                "required_through": "2026-06-29",
                "settled_through": "2026-06-28",
            },
        )

    async def test_measure_before_and_after(self):
        mod = _load_module()

        def route(body):
            self.assertNotIn("dimensions", body)
            gain = body["startDate"] == "2026-06-22"
            return {
                "rows": [
                    {
                        "clicks": 20 if gain else 10,
                        "ctr": 0.2 if gain else 0.1,
                        "impressions": 100,
                    }
                ]
            }

        with patch.object(
            mod, "get_gsc_service", return_value=_routed_service(route, FRESH)
        ):
            result = await mod.measure_page_change(SITE, PAGE, "2026-06-21", 7)
        self.assertEqual(result["before"]["start"], "2026-06-14")
        self.assertEqual(result["before"]["end"], "2026-06-20")
        self.assertEqual(result["after"]["end"], "2026-06-28")
        self.assertEqual(
            result["after_minus_before"],
            {"clicks": 10, "ctr_percentage_points": 10, "impressions": 0},
        )

    async def test_no_data_is_not_zero(self):
        mod = _load_module()
        with patch.object(
            mod, "get_gsc_service", return_value=_routed_service(lambda body: {}, FRESH)
        ):
            result = await mod.measure_page_change(SITE, PAGE, "2026-06-21", 7)
        self.assertEqual(result["status"], "missing_data")
        self.assertEqual(result["after_minus_before"], {})

    async def test_bad_inputs_never_authenticate(self):
        mod = _load_module({"GSC_ALLOWED_SITES": SITE + "," + PAGE})
        with patch.object(mod, "get_gsc_service") as auth:
            for url in [
                "https://example.com.evil.org/",
                "https://notexample.com/",
                "https://user@example.com/",
                "file:///tmp/private",
                "https://example.com/#fragment",
            ]:
                self.assertTrue((await mod.plan_page_fix(SITE, url)).is_error)
            self.assertTrue(
                (await mod.plan_page_fix(PAGE, "https://example.com/other/")).is_error
            )
            self.assertTrue(
                (await mod.measure_page_change(SITE, PAGE, "2026-02-30")).is_error
            )
            self.assertTrue(
                (await mod.measure_page_change(SITE, PAGE, "2026-02-10", 5)).is_error
            )
            self.assertTrue(
                (await mod.audit_page_html(SITE, PAGE, "x" * 500001)).is_error
            )
            self.assertTrue(
                (await mod.plan_page_fix(PAGE, PAGE + "%2e%2e/other")).is_error
            )
            auth.assert_not_called()

    async def test_audit_is_local_and_does_not_echo_markup(self):
        mod = _load_module()
        with patch.object(mod, "get_gsc_service") as auth:
            clean = await mod.audit_page_html(SITE, PAGE, PUBLIC)
            self.assertEqual(clean["findings"], [])
            data = await mod.audit_page_html(
                SITE,
                PAGE,
                PUBLIC
                + """
            <title>DO_NOT_ECHO</title><meta name=googlebot content="nofollow,NOINDEX">
            <img><link rel=canonical href="/wrong/"><script type="application/ld+json">{</script>""",
            )
            auth.assert_not_called()
        self.assertNotIn("DO_NOT_ECHO", json.dumps(data))
        self.assertEqual(
            {item["code"] for item in data["findings"]},
            {
                "title_review",
                "noindex",
                "missing_alt",
                "multiple_canonicals",
                "invalid_json_ld",
            },
        )

    async def test_inclusive_one_day(self):
        mod = _load_module()
        api = _routed_service(lambda body: {"rows": []}, FRESH)
        with patch.object(mod, "get_gsc_service", return_value=api):
            await mod.get_search_analytics(SITE, days=1)
        requests = [b for b in _bodies(api) if b.get("dimensions") == ["query"]]
        self.assertTrue(requests)
        self.assertEqual(requests[0]["startDate"], requests[0]["endDate"])

    async def test_top_k_is_stable(self):
        mod = _load_module()

        def route(body):
            old = body["startDate"] == "2026-05-04"
            return {
                "rows": [
                    {
                        "keys": [f"page-{i:03}"],
                        "clicks": 10 if old else 8,
                        "impressions": 100,
                    }
                    for i in range(200)
                ]
            }

        with patch.object(
            mod, "get_gsc_service", return_value=_routed_service(route, FRESH)
        ):
            data = json.loads(await mod.prioritize_pages(SITE, limit=2))
        self.assertEqual(data["declining_pages"], 200)
        self.assertEqual(
            [row["page"] for row in data["priorities"]], ["page-000", "page-001"]
        )


class TestBuild(unittest.TestCase):
    def test_shared_template(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "blog").mkdir()
            (root / "blog/index.html").write_text(PUBLIC, encoding="utf8")
            (root / "other.html").write_text(
                PUBLIC.replace("/blog/", "/other.html").replace("Blog", "Other"),
                encoding="utf8",
            )
            before = gsc_verify.scan(root, "https://example.com/")
            self.assertFalse(gsc_verify.compare(before, before)["regressions"])
            (root / "other.html").write_text(PUBLIC, encoding="utf8")
            after = gsc_verify.scan(root, "https://example.com/")
            result = gsc_verify.compare(before, after)
            self.assertCountEqual(
                [item["code"] for item in result["regressions"]],
                ["duplicate_title", "duplicate_title", "duplicate_h1", "duplicate_h1", "canonical_differs", "schema_types_removed"],
            )
            self.assertEqual(len(gsc_verify.compare(after, before)["improvements"]), 5)
            self.assertEqual(
                gsc_verify.compare(before, {})["regressions"][0]["code"], "removed_page"
            )
