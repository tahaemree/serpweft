import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch, AsyncMock
from test_agent import SITE, PAGE, FRESH
from test_gsc_server import _load_module, _routed_service
from test_workflow import workload
from test_opportunities import row
import gsc_verify as verify
import gsc_opportunities as opps


class Regression(unittest.IsolatedAsyncioTestCase):
    def test_html_losses(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "index.html"
            file.write_text(
                '<h1>A</h1><h1>B</h1><meta name="robots" content="noindex"><script type="application/ld+json">{"@type":"Product"}</script>'
            )
            old = verify.scan(file.parent, PAGE)
            file.write_text("")
            diff = verify.compare(old, verify.scan(file.parent, PAGE))
            self.assertEqual(
                {r["code"] for r in diff["regressions"]},
                {"h1_missing", "noindex_removed", "schema_types_removed"},
            )

    async def test_quota_not_verdict(self):
        m = _load_module()
        with (
            patch.object(
                m,
                "get_gsc_service",
                return_value=_routed_service(
                    lambda b: {} if b.get("dimensions") == ["query"] else workload(b),
                    FRESH,
                ),
            ),
            patch.object(
                m,
                "_inspect_single_url",
                new_callable=AsyncMock,
                return_value={"error": "429"},
            ),
        ):
            self.assertEqual(
                (await m.seo_health_report(SITE, inspect_top=1))["tasks"][0]["action"],
                "inspection_failed",
            )
            self.assertIn(
                "inspection_failed",
                (await m.plan_page_fix(SITE, PAGE, include_inspection=True))[
                    "evidence_limits"
                ],
            )

    def test_backlog(self):
        self.assertEqual(
            opps.backlog(
                [[], [row("a", 1), row("b", 1000)], [row("b", 1)]], [[], []], 1, False
            )[0]["page"],
            "b",
        )

    async def test_window_reuse(self):
        import asyncio

        m = _load_module()
        api = _routed_service(workload, FRESH)
        with patch.object(m, "get_gsc_service", return_value=api):
            await m.seo_health_report(SITE)
            await asyncio.gather(
                m.find_content_decay(SITE),
                m.find_keyword_cannibalization(SITE),
                m.prioritize_pages(SITE),
            )
        self.assertEqual(api.searchanalytics().query.call_count, 8)
        self.assertEqual(m._usage["window_hits"], 7)

    async def test_date_error(self):
        m = _load_module()
        with (
            patch.object(m, "get_gsc_service"),
            patch.object(m, "_execute", side_effect=m.gsc_auth.AuthError("quota")),
        ):
            self.assertIn("quota", (await m.seo_health_report(SITE)).content[0].text)

    def test_versions(self):
        import json, tomllib

        config = tomllib.loads(Path("pyproject.toml").read_text())
        for path in [
            "manifest.json",
            ".cursor-plugin/plugin.json",
            ".claude-plugin/plugin.json",
        ]:
            self.assertEqual(
                json.loads(Path(path).read_text(encoding="utf8"))["version"],
                config["project"]["version"],
            )
        self.assertEqual(
            json.loads(Path("manifest.json").read_text(encoding="utf8"))["user_config"][
                "data_state"
            ]["default"],
            "all",
        )
        for module in config["tool"]["setuptools"]["py-modules"]:
            for path in ["scripts/build_mcpb.sh", "Dockerfile", ".dockerignore"]:
                self.assertIn(module + ".py", Path(path).read_text())

    async def test_refresh_once_and_quota_guard(self):
        from unittest.mock import MagicMock
        from google.oauth2.credentials import Credentials

        m = _load_module()
        req = MagicMock()
        req.http.credentials = Credentials("old")
        response = MagicMock(status=401)
        req.execute.side_effect = [m.HttpError(response, b"{}"), {"ok": True}]
        with patch.object(
            m._session, "access_copy", return_value=Credentials("new")
        ) as refresh:
            self.assertTrue((await m._execute(req))["ok"])
            refresh.assert_called_once_with("old")
        response.status = 429
        response.get.return_value = "60"
        req.execute.side_effect = m.HttpError(response, b"{}")
        with self.assertRaises(m.HttpError):
            await m._execute(req)
        with self.assertRaises(m.gsc_auth.AuthError):
            await m._execute(req)
        self.assertEqual(req.execute.call_count, 3)

    def test_mix_noise_and_outlier(self):
        def window(x, y):
            return {
                "totals": {"impressions": x + y},
                "devices": [
                    {"keys": [k], "impressions": n, "clicks": n * r}
                    for k, n, r in [("d", x, 0.08), ("m", y, 0.02)]
                ],
            }

        self.assertEqual(
            opps.device_shift(window(1000, 1000), window(500, 1500)),
            {"device_mix_pp": -1.5, "within_device_ctr_pp": 0},
        )
        for n in [1, 10]:
            u = opps.uncertainty(
                *[dict(clicks=i * n, impressions=1000 * n) for i in [10, 14]]
            )
            self.assertEqual(u["weak_signal"], n == 1)
        self.assertFalse(
            opps.quick_wins(
                [
                    dict(row(PAGE, c, str(i)), impressions=n)
                    for i, (c, n) in enumerate([(3000, 10000)] + [(40, 1000)] * 3)
                ],
                10,
            )
        )

    async def test_rest(self):
        m = _load_module()

        def route(b):
            return {
                "rows": [
                    {
                        "clicks": (500 if "dimensionFilterGroups" in b else 1000)
                        + (0 if b["startDate"] == "2026-06-14" else 200)
                    }
                ]
            }

        with patch.object(
            m, "get_gsc_service", return_value=_routed_service(route, FRESH)
        ):
            self.assertEqual(
                (await m.measure_page_change(SITE, PAGE, "2026-06-21", 7))[
                    "page_minus_rest_pp"
                ],
                40,
            )

    async def test_unexplained_loss(self):
        m = _load_module()

        def route(b):
            old = b["startDate"] == "2026-05-04"
            if b.get("dimensions"):
                return {
                    "rows": [
                        row("a", 120 if old else 99),
                        row("b" if old else "d", 80 if old else 1),
                    ]
                }
            return {"rows": [{"clicks": 200 if old else 100, "impressions": 500}]}

        with patch.object(
            m, "get_gsc_service", return_value=_routed_service(route, FRESH)
        ):
            result = await m.plan_page_fix(SITE, PAGE)
            self.assertEqual(result["explained_loss_share"], 0.21)
            self.assertEqual(result["confidence"], "low")

    async def test_scope_and_compact(self):
        m = _load_module()
        api = _routed_service(workload, FRESH)
        with patch.object(m, "get_gsc_service", return_value=api) as service:
            self.assertTrue(
                (
                    await m.seo_health_report(SITE, page_prefix="https://other.com/")
                ).is_error
            )
            service.assert_not_called()
            report = await m.seo_health_report(
                SITE,
                page_prefix=PAGE,
                countries="tur",
                devices="mobile",
                detail="compact",
            )
            self.assertNotIn("page_windows", report)
            self.assertEqual(
                report["tasks"][0]["next_call"]["arguments"]["countries"], "tur"
            )
            from test_gsc_server import _bodies

            self.assertEqual(len(_bodies(api)), 7)
            for b in _bodies(api):
                g = b["dimensionFilterGroups"][0]
                self.assertEqual(len(g["filterLists"]), 2)
                self.assertIn(r"example\.com", g["filters"][0]["expression"])

    async def test_mcp_contract(self):
        m = _load_module()
        tools = {t.name: t for t in await m.mcp.list_tools()}
        self.assertTrue(all(t.output_schema for t in tools.values()))
        import re

        for skill in Path("skills").glob("*/SKILL.md"):
            for name in re.findall(
                r"`([a-z]+_[a-z_]+)`", skill.read_text(encoding="utf8")
            ):
                if name.startswith(
                    (
                        "get_",
                        "find_",
                        "plan_",
                        "inspect_",
                        "batch_",
                        "list_",
                        "measure_",
                        "track_",
                        "audit_",
                        "seo_health_",
                    )
                ):
                    self.assertIn(name, tools)
        self.assertIn(
            "sort_by", tools["get_advanced_search_analytics"].input_schema["properties"]
        )

    def test_sitemap_and_impact(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "index.html"
            path.write_text("<title>A</title>")
            before = verify.scan(root, PAGE)
            path.write_text(
                '<title>B</title><meta name=robots content=noindex><link rel=canonical href="/else/">'
            )
            after = verify.scan(root, PAGE)
            self.assertEqual(verify.impact(before, after)["affected_pages"], 1)
            xml = root / "sitemap.xml"
            xml.write_text(
                f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{PAGE}</loc></url><url><loc>{PAGE}deleted</loc></url></urlset>'
            )
            self.assertEqual(
                {r["code"] for r in verify.sitemap_issues(xml, after, PAGE)},
                {
                    "sitemap_noindex",
                    "sitemap_missing_file",
                    "sitemap_canonical_differs",
                },
            )
            xml.write_text("<!DOCTYPE urlset><urlset/>")
            with self.assertRaises(ValueError):
                list(verify.sitemap_issues(xml, after, PAGE))

    async def test_history_is_local_and_scoped(self):
        import os
        import gsc_experiments as e

        m = _load_module()
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, {"GSC_EXPERIMENTS_DIR": tmp}),
            patch.object(m, "get_gsc_service") as service,
        ):
            e.save("one", SITE, PAGE, "2026-01-01", "title", "ctr")
            e.save("two", "sc-domain:other.com", "https://other.com/", "2026-02-01")
            record = e.load("one", SITE)
            result = {
                "status": "complete",
                "after_minus_before": {"clicks": -15},
                "queries": ["private"],
            }
            e.snapshot(record, 7, result)
            with self.assertRaises(FileExistsError):
                e.snapshot(record, 7, result)
            with self.assertRaises(ValueError):
                e.snapshot(record, 14, {"status": "pending"})
            history = await m.seo_history(SITE, days=7)
            self.assertEqual(history["matched"], 1)
            self.assertEqual(history["review_before_repeating"], ["one"])
            self.assertNotIn("private", str(history))
            self.assertEqual((await m.seo_history(SITE, kind="schema"))["matched"], 0)
            self.assertEqual(
                (await m.seo_history(SITE))["records"][0]["outcome"]["status"],
                "unmeasured",
            )
            service.assert_not_called()

    async def test_preview(self):
        m = _load_module()
        import os

        def route(b):
            if b.get("dimensions") == ["device"]:
                return {"rows": [dict(keys=["MOBILE"], clicks=20, impressions=200)]}
            if b.get("dimensions") == ["query"]:
                return {"rows": [row("q", 20)]}
            return {"rows": [dict(clicks=20, impressions=200)]}

        with (
            patch.dict(os.environ, {"GSC_EXPERIMENTS_DIR": ""}),
            patch.object(
                m, "get_gsc_service", return_value=_routed_service(route, FRESH)
            ) as service,
        ):
            self.assertTrue(
                (
                    await m.preview_seo_change(SITE, PAGE, "content", ["../draft"])
                ).is_error
            )
            service.assert_not_called()
            result = await m.preview_seo_change(
                SITE, PAGE, "template", ["src/blog.ts"], 12, "<h1>Example</h1>"
            )
            self.assertEqual(result["risk"], "high")
            self.assertIn("test_sibling_routes_and_locales", result["checks"])
            self.assertFalse(result["ready_for_edit"])
            self.assertEqual(result["verify"]["max_affected"], 12)
            self.assertEqual(result["deployment_plan"]["measure"]["days"], [7, 14, 28])
            self.assertIn("ctr_uncertainty", result["evidence"])
            self.assertNotIn("Example", str(result))
