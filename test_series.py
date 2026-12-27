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
            self.assertTrue((await m.get_search_analytics(SITE, dimensions="wat")).isError)
            result = await m.get_advanced_search_analytics(SITE, dimensions="brandedClassification",
                                                           filter_dimension="query", filter_expression="x")
            self.assertTrue(result.isError)
            api.assert_not_called()
