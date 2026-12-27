import unittest
from unittest.mock import patch
import gsc_opportunities as o
from test_agent import SITE, PAGE, FRESH
from test_gsc_server import _load_module, _routed_service


def row(page, clicks, query=None):
    return {
        "keys": [query, page] if query else [page],
        "clicks": clicks,
        "impressions": 100,
        "position": 7,
    }


class Opportunities(unittest.IsolatedAsyncioTestCase):
    def test_leadership_and_order(self):
        a, b = (
            [row("a", 10, "q"), row("b", 2, "q")],
            [row("b", 8, "q"), row("a", 1, "q")],
        )
        self.assertTrue(o.overlaps(a, b, 10)[0]["leader_changed"])
        self.assertIsNone(o.overlaps([], b, 10)[0]["leader_changed"])

    def test_leave_one_out(self):
        rows = [row(PAGE, i, str(i)) for i in (1, 10, 11, 12)]
        self.assertEqual(o.quick_wins(rows, 1)[0]["illustrative_gap_clicks"], 10)
        self.assertFalse(o.quick_wins(rows[:3], 1))

    def test_pillar_tiebreak(self):
        pages = [[], [row("a", 8), row("b", 8)], [row("a", 2), row("b", 2)]]
        tasks = o.backlog(pages, [[], []], 5, False, {"b"})
        self.assertEqual([t["page"] for t in tasks], ["b", "a"])

    async def test_graph_excludes_existing_sources(self):
        mod = _load_module()
        urls = [PAGE, PAGE + "a", PAGE + "b"]
        rows = [row(url, 5, q) for url in urls for q in ("one", "two")]
        with patch.object(mod, "_web_windows", return_value=([], [rows])), patch.object(
            mod, "_project_data", return_value={PAGE: {"sources": [urls[1]]}}
        ):
            result = await mod.find_internal_link_opportunities(SITE, PAGE)
        self.assertEqual([c["source"] for c in result["candidates"]], [urls[2]])

    def test_links(self):
        rows = [row(url, 5, q) for url in ("a", "b", "c") for q in ("x", "y")]
        self.assertEqual([r["source"] for r in o.links(rows, "a", {"b"}, 5)], ["c"])
        self.assertFalse(o.links(rows, "missing", set(), 5))

    async def test_decay(self):
        m = _load_module()

        def route(b):
            clicks = {"2026-04-06": 50, "2026-05-04": 40, "2026-06-01": 25}[
                b["startDate"]
            ]
            return {"rows": [row(PAGE, clicks), row("https://other.org/", clicks)]}

        with patch.object(
            m, "get_gsc_service", return_value=_routed_service(route, FRESH)
        ):
            r = await m.find_content_decay(SITE)
        self.assertEqual(len(r["candidates"]), 1)
        self.assertEqual(r["candidates"][0]["change_pct"], -50)
        self.assertEqual(len(r["windows"]), 3)
