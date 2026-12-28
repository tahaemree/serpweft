import asyncio
import json
import unittest
from unittest.mock import MagicMock, patch

from test_gsc_server import _load_module, _routed_service

SITE = "https://example.com/"


class Reliability(unittest.IsolatedAsyncioTestCase):
    async def test_freshness_single_flight_and_backoff(self):
        mod = _load_module()
        for key, response in [
            ("a", {"metadata": {"firstIncompleteDate": "2026-02-20"}}),
            ("b", ValueError()),
        ]:
            with patch.object(mod, "_execute", side_effect=[response]) as api:
                values = await asyncio.gather(
                    *(mod._settled_through(MagicMock(), key) for _ in range(10))
                )
                self.assertEqual(api.await_count, 1)
                self.assertEqual(len(set(values)), 1)

    async def test_deduplicate_without_reordering(self):
        mod = _load_module()
        with patch.object(mod, "get_gsc_service") as build:
            inspect = build.return_value.urlInspection().index().inspect
            inspect.return_value.execute.return_value = {}
            urls = [SITE + str(i % 8) for i in range(10)]
            result = json.loads(await mod.batch_url_inspection(SITE, "\n".join(urls)))
            self.assertEqual(build.call_count, 1)
            self.assertEqual(inspect.call_count, 8)
            self.assertEqual([row["url"] for row in result["results"]], urls)

    async def test_transient_retry(self):
        mod = _load_module()
        req = MagicMock()
        resp = MagicMock(status=503)
        resp.get.return_value = "1"
        req.execute.side_effect = [mod.HttpError(resp, b"{}"), {"ok": 1}]
        with patch.object(asyncio, "sleep") as sleep:
            self.assertEqual(await mod._execute(req), {"ok": 1})
            sleep.assert_awaited_once()

    async def test_invalid_input_no_auth(self):
        m = _load_module()
        with patch.object(m, "get_gsc_service") as api:
            for args in [
                {"filters": "[1]"},
                {"row_limit": 0},
                {"start_row": -1},
                {"start_date": "bad"},
                {"dimensions": "page,"},
            ]:
                self.assertTrue(
                    (await m.get_advanced_search_analytics(SITE, **args)).is_error
                )
            api.assert_not_called()

    async def test_partial_rows_keep_totals(self):
        m = _load_module()
        api = _routed_service(
            lambda b: (
                {"rows": []}
                if b.get("dimensions")
                else {"rows": [{"clicks": 45, "impressions": 950}]}
            )
        )
        with patch.object(m, "get_gsc_service", return_value=api):
            for fn in [m.get_search_analytics, m.get_advanced_search_analytics]:
                result = json.loads(await fn(SITE))
                self.assertEqual(result["coverage"]["total_clicks"], 45)
        self.assertEqual(
            m._freshness("2026-01-04", "final", "2026-01-07")["truncated_days"], 3
        )
        self.assertFalse(m._losers([], [{"keys": ["A"], "clicks": 500}], 10))
        self.assertIsNone(
            m._step_down(
                [
                    {"date": f"2026-01-{i:02}", "clicks": 30 - i}
                    for i in range(1, 16)
                    if i != 7
                ]
            )
        )
