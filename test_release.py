import json
import tempfile
import unittest
from io import StringIO
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import patch, AsyncMock
import gsc_verify
from test_agent import SITE, PAGE, FRESH
from test_gsc_server import _load_module, _routed_service
from test_workflow import workload


class Release(unittest.IsolatedAsyncioTestCase):
    async def test_health_without_duplicate_calls(self):
        mod = _load_module()
        api = _routed_service(workload, FRESH)
        with (
            patch.object(mod, "get_gsc_service", return_value=api),
            patch.object(
                mod,
                "_inspect_single_url",
                new_callable=AsyncMock,
                return_value={"index_verdict": "FAIL"},
            ) as check,
        ):
            report = await mod.seo_health_report(SITE, inspect_top=1)
            check.assert_awaited_once_with(api, SITE, PAGE)
        self.assertEqual(api.searchanalytics().query.call_count, 8)
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["query_windows"][-1]["clicks_share"], 0.4762)
        self.assertEqual(report["click_delta"], 0)
        task = report["tasks"][0]
        self.assertEqual(task["action"], "verify_indexing")
        self.assertEqual(
            task["next_call"]["arguments"], {"site_url": SITE, "page_url": PAGE}
        )

    async def test_unknown_dates_and_empty_totals(self):
        for fresh, expected in [({}, "freshness_unknown"), (FRESH, "missing_totals")]:
            mod = _load_module()
            api = _routed_service(lambda body: {}, fresh)
            with patch.object(mod, "get_gsc_service", return_value=api):
                result = await mod.seo_health_report(SITE)
            self.assertEqual(result["status"], expected)
            self.assertEqual(result["tasks"], [])
            self.assertLessEqual(api.searchanalytics().query.call_count, 3)

    async def test_partial_data_and_missing_candidate(self):
        def route(body):
            if body.get("dimensions") == ["page"] and body["endDate"] == "2026-06-28":
                return {}
            return workload(body)

        mod = _load_module()
        with patch.object(
            mod, "get_gsc_service", return_value=_routed_service(route, FRESH)
        ):
            report = await mod.seo_health_report(SITE)
            priority = json.loads(await mod.prioritize_pages(SITE))
        self.assertEqual(report["status"], "partial")
        self.assertIsNone(
            report["tasks"][0]["signals"][0]["evidence"]["current_clicks"]
        )
        self.assertIsNone(priority["dropped_candidates"][0]["current_clicks"])
        self.assertEqual(priority["priorities"], [])

    async def test_page_two_does_not_repeat_totals(self):
        mod = _load_module()
        api = _routed_service(
            lambda body: {"rows": [{"keys": ["q"], "clicks": 5, "impressions": 100}]},
            FRESH,
        )
        with patch.object(mod, "get_gsc_service", return_value=api):
            await mod.get_advanced_search_analytics(SITE, row_limit=1)
            page = json.loads(
                await mod.get_advanced_search_analytics(SITE, row_limit=1, start_row=1)
            )
        self.assertNotIn("coverage", page)
        self.assertEqual(api.searchanalytics().query.call_count, 4)

    async def test_device_check(self):
        mod = _load_module()

        def route(body):
            if body.get("dimensions") == ["device"]:
                return {"rows": [{"keys": ["MOBILE"], "clicks": 5}]}
            return {}

        with patch.object(
            mod, "get_gsc_service", return_value=_routed_service(route, FRESH)
        ):
            report = await mod.plan_page_fix(SITE, PAGE, include_devices=True)
        self.assertEqual(report["current"]["devices"][0]["keys"], ["MOBILE"])
        self.assertEqual(report["confidence"], "low")

    async def test_structured_data_summary(self):
        mod = _load_module()
        html = '<script type="application/ld+json">{"@graph":[{"@type":["Product","Thing"]},{"name":"sample"}]}</script>'
        data = await mod.audit_page_html(SITE, PAGE, html, True)
        self.assertEqual(data["metadata"]["schema_types"], ["Product", "Thing"])
        self.assertEqual(data["counts"]["untyped_json_ld"], 1)
        self.assertNotIn("sample", str(data))

    def test_verifier_exit_codes(self):
        with tempfile.TemporaryDirectory() as root:
            before, after = Path(root) / "before", Path(root) / "after"
            before.mkdir()
            after.mkdir()
            (before / "index.html").write_text("<title>Home</title>")
            for html, code in [
                (None, 2),
                ("<title>Home</title>", 0),
                ("<meta name=robots content=noindex>", 1),
            ]:
                if html:
                    (after / "index.html").write_text(html)
                with (
                    patch(
                        "sys.argv",
                        [
                            "gsc-verify",
                            "--before",
                            str(before),
                            "--after",
                            str(after),
                            "--base",
                            "https://example.org/",
                        ],
                    ),
                    redirect_stdout(StringIO()),
                    redirect_stderr(StringIO()),
                    self.assertRaises(SystemExit) as cm,
                ):
                    gsc_verify.main()
                self.assertEqual(cm.exception.code, code)

class Weights(unittest.IsolatedAsyncioTestCase):
    async def test_private_export(self):
        mod = _load_module()
        base = PAGE.rsplit("/", 1)[0] + "/"
        rows = [{"keys": [base + key], "clicks": count} for key, count in
                [("", 300), ("a.html", 700), ("private?secret", 100)]]
        with tempfile.TemporaryDirectory() as d, (
            patch.object(mod, "get_gsc_service", return_value=object())
        ), patch.object(mod, "_required_date", return_value="2026-01-28"), patch.object(
            mod, "_final_window", return_value={"rows": rows}
        ):
            root = Path(d)
            output = root / "weights.json"
            for path in ("index.html", "a.html"):
                (root / path).write_text("<title>Page</title>")
            report = await mod.export_weights(SITE, base, d, "file", output)
            self.assertEqual(report["unmatched_clicks"], 100)
            weights = json.loads(output.read_text())
            self.assertEqual(weights, {"a.html": 700, "index.html": 300})
            old = gsc_verify.scan(root, base)
            (root / "index.html").write_text('<title>Page</title><meta name="robots" content="noindex">')
            self.assertEqual(gsc_verify.impact(old, gsc_verify.scan(root, base), weights)["at_risk_share"], .3)
            with self.assertRaises(FileExistsError):
                await mod.export_weights(SITE, base, d, "file", output)

class Efficiency(unittest.IsolatedAsyncioTestCase):
    async def test_compact_and_pagination(self):
        m = _load_module()
        rows = [{"keys": [str(i)], "clicks": i, "impressions": i+1} for i in range(25001)]
        service = _routed_service(lambda b: {"rows": rows[b.get("startRow",0):][:b.get("rowLimit",1)]}, FRESH)
        with patch.object(m, "get_gsc_service", return_value=service):
            result = json.loads(await m.get_advanced_search_analytics(SITE, row_limit=25000, max_pages=2))
        self.assertEqual(result["pagination"]["row_count"], 25001)
        self.assertEqual(len(result["rows"]), 100)
        table = {}
        m._display_rows(table, result["rows"], 100, "tsv")
        self.assertLess(len(table["rows_tsv"]), .6 * len(json.dumps(result["rows"])))
        tools = await m.mcp.list_tools()
        self.assertTrue(all(t.output_schema["properties"] for t in tools))

    async def test_restart_isolation(self):
        with tempfile.TemporaryDirectory() as d:
            env = {"SERPWEFT_CACHE_DB": str(Path(d).resolve() / "private.db")}
            service = _routed_service(lambda b: {"rows": [{"clicks": 10}]}, FRESH)
            for identity in ("one", "one", "two"):
                mod = _load_module(env)
                mod._session.cache_identity = identity
                await mod._final_window(service, SITE, {"dataState":"final"})
            self.assertEqual(service.searchanalytics().query.call_count, 2)


class Deployment(unittest.IsolatedAsyncioTestCase):
    async def test_revision_and_single_pass(self):
        import os
        mod = _load_module()
        e = mod.experiments
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"GSC_EXPERIMENTS_DIR": folder}):
            summary = e.markup_summary(PAGE, '<title>HIDDEN</title><meta name="description" content="PRIVATE">')
            e.save("old", SITE, PAGE, "2025-01-01")
            e.save("new", SITE, PAGE, "2025-01-02", "title", actor="editor", note="Scoped change",
                   summary=summary, commit="1234567")
            record = e.load("new", SITE)
            self.assertEqual(record["summary"]["titles"]["length"], 6)
            self.assertNotIn("HIDDEN", json.dumps(record))
            self.assertNotIn("PRIVATE", json.dumps(record))
            e.snapshot(record, 7, {"status": "complete", "after_minus_before": {"clicks": -2}})
            with patch.object(e, "load", wraps=e.load) as read, patch.object(e, "outcome", wraps=e.outcome) as outcome:
                recent, exact = e.preview_history(SITE, PAGE, "title", 7)
                self.assertEqual(read.call_count, 2)
                self.assertEqual(outcome.call_count, 2)
            self.assertEqual(recent["review_before_repeating"], ["new"])
            self.assertEqual(exact["matched"], 2)
            with patch.object(mod, "measure_page_change", return_value={"status": "pending"}):
                report = await mod.track_seo_experiment(SITE, "new")
            self.assertEqual(report["saved_milestones"]["7"]["status"], "down")
            self.assertEqual(report["saved_milestones"]["28"]["status"], "unmeasured")
            for bad in ({"commit": "../abc"}, {"summary": {"html": "secret"}}, {"note": "x"*501},
                        {"summary": {"titles": {"sha256": "invalid", "length": 1}}}):
                with self.assertRaises(ValueError):
                    e.save("invalid", SITE, PAGE, "2025-01-01", **bad)

    async def test_hourly_and_budget(self):
        from unittest.mock import MagicMock
        m = _load_module({"SERPWEFT_INSPECTION_BUDGET": "1"})
        request = MagicMock(methodId="searchconsole.urlInspection.index.inspect")
        await m._execute(request)
        with self.assertRaises(m.gsc_auth.AuthError):
            await m._execute(request)
        self.assertEqual((await m.doctor())["inspection_session_remaining"], 0)
        query = AsyncMock(return_value=({"rows": [{"keys":["12"], "clicks": 2}],
                           "metadata":{"first_incomplete_hour":"2026-01-01T11:00:00-08:00"}}, None))
        with patch.object(m, "get_gsc_service"), patch.object(m, "_query_with_total", query), patch.object(
            m, "_settled_through", return_value="2025-12-31"
        ):
            data = json.loads(await m.get_advanced_search_analytics(
                SITE, dimensions="hour", start_date="2026-01-01", end_date="2026-01-01"))
        self.assertEqual(query.call_args.args[2]["dataState"], "hourly_all")
        self.assertTrue(data["freshness"]["window_includes_unsettled_days"])
        self.assertIsNotNone(data["first_incomplete_hour"])
