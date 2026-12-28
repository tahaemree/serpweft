import unittest
from unittest.mock import patch
from test_agent import SITE
from test_gsc_server import _load_module


class Series(unittest.IsolatedAsyncioTestCase):
    async def test_invalid(self):
        with self.assertRaises(ValueError):
            _load_module({"SERPWEFT_INSPECTION_BUDGET": "-1"})
        m = _load_module()
        with patch.object(m, "get_gsc_service") as api:
            self.assertTrue((await m.get_search_analytics(SITE, dimensions="wat")).is_error)
            result = await m.get_advanced_search_analytics(SITE, dimensions="brandedClassification",
                                                           filter_dimension="query", filter_expression="x")
            self.assertTrue(result.is_error)
            api.assert_not_called()

    async def test_scheduler(self):
        from unittest.mock import AsyncMock
        m = _load_module()
        record = {"deployed_on":"2025-01-01"}
        saved = set()
        api = AsyncMock(return_value=dict(experiment=record,confounded_by=[],measurement={"status":"complete"}))
        with patch.object(m,"ALLOWED_SITES",{SITE}), patch.object(m,"track_seo_experiment",api), patch.multiple(
            m.experiments, load=lambda *a: record, overlaps=lambda r,d: d==28,
            outcome=lambda r,d: {"status":"up" if d in saved else "unmeasured"},
            snapshot=lambda r,d,x: saved.add(d)):
            self.assertEqual(await m.monitor(SITE,"test"), {7:"recorded",14:"recorded",28:"confounded"})
            self.assertEqual((await m.monitor(SITE,"test"))[7],"saved")
            self.assertEqual(api.await_count,2)

    async def test_business_tasks(self):
        from test_v530 import _sample_data
        m = _load_module()
        data = _sample_data()
        site = "sc-domain:example.com"
        data.update(site=site, order="business_context")
        dates, pages = [], []
        for key in ("previous","current"):
            row = data["gsc"][key]
            dates.append(dict(start=row["start"],end=row["end"],capped=False))
            pages.append(row["rows"])
            data["ga4"][key]["coverage"]["timezone"] = "America/Los_Angeles"
        tasks = m.opps.backlog([pages[0],*pages],[[],[]],10,False)
        enriched, status = m._business_tasks(site,{},dates,pages,tasks,data)
        self.assertEqual(status["status"], "aligned")
        self.assertIn("value", enriched[0])
        data["ga4"]["current"]["coverage"]["timezone"]="UTC"
        self.assertEqual(m._business_tasks(site,{},dates,pages,tasks,data)[1]["status"],"alignment_mismatch")
