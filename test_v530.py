import copy
import json
import unittest

from gsc_ops import analytics
from gsc_opportunities import backlog
from gsc_value import value_report


def _ga4_export(start, end, rows, *, timezone="UTC", currency=None, channel="Organic Search",
                coverage=None, origin="https://example.com", revenue_by_path=None):
    base = analytics({
        "origin": origin,
        "start": start,
        "end": end,
        "rows": rows,
        "coverage": coverage if coverage is not None else {
            "capped": False,
            "thresholded": False,
            "other": False,
            "timezone": timezone,
        },
    })
    if channel != "Organic Search":
        base["channel"] = channel
    if currency is not None:
        base["currency"] = currency
    if revenue_by_path:
        for path, rev in revenue_by_path.items():
            base["pages"][origin + path]["revenue"] = rev
    return base


def _sample_data(**overrides):
    data = {
        "gsc": {
            "timezone": "UTC",
            "coverage": {"capped": False, "sampled": False},
            "previous": {
                "start": "2026-10-01",
                "end": "2026-10-28",
                "rows": [
                    {"keys": ["https://example.com/a"], "clicks": 100, "impressions": 1000},
                    {"keys": ["https://example.com/b"], "clicks": 100, "impressions": 1000},
                    {"keys": ["https://example.com/c"], "clicks": 80, "impressions": 1000},
                ],
            },
            "current": {
                "start": "2026-10-29",
                "end": "2026-11-25",
                "rows": [
                    {"keys": ["https://example.com/a"], "clicks": 80, "impressions": 1000},
                    {"keys": ["https://example.com/b"], "clicks": 80, "impressions": 1000},
                    {"keys": ["https://example.com/c"], "clicks": 40, "impressions": 1000},
                ],
            },
        },
        "ga4": {
            "previous": _ga4_export(
                "2026-10-01",
                "2026-10-28",
                [("/a", 100, 5), ("/b", 100, 50), ("/c", 80, 1)],
            ),
            "current": _ga4_export(
                "2026-10-29",
                "2026-11-25",
                [("/a", 80, 4), ("/b", 80, 40), ("/c", 40, 0)],
            ),
        },
    }
    data.update(overrides)
    return data


class TestValueReport(unittest.TestCase):
    def test_aligned_report_with_backlog_shape_and_no_mutation(self):
        data = _sample_data()
        tasks = backlog(
            [
                data["gsc"]["previous"]["rows"],
                data["gsc"]["previous"]["rows"],
                data["gsc"]["current"]["rows"],
            ],
            [[], []],
            limit=10,
            capped=False,
        )
        data["backlog"] = tasks
        snapshot = copy.deepcopy(data)

        report = value_report(data)
        self.assertEqual(data, snapshot)
        # Output must be strict JSON without NaN/Infinity.
        json.dumps(report, allow_nan=False)

        self.assertTrue(report["aligned"])
        self.assertFalse(report["query_attribution"])
        self.assertEqual(report["attribution"], "page_level_only")
        self.assertEqual(report["mismatches"], [])
        self.assertEqual(report["warnings"], [])
        self.assertEqual(report["periods"]["gap_days"], 0)
        self.assertTrue(report["periods"]["contiguous"])
        self.assertEqual(report["ranking"]["mode"], "default")
        self.assertFalse(report["ranking"]["applied"])
        # Default mode preserves supplied backlog order (/c lost 40, then /a and /b lost 20).
        self.assertEqual([t["page"] for t in report["tasks"]], [t["page"] for t in tasks])
        for task in report["tasks"]:
            for key in ("page", "priority", "signals", "verify", "action", "value"):
                self.assertIn(key, task)

    def test_opt_in_business_context_order_equal_losses_higher_events_first(self):
        data = _sample_data(order="business_context")
        report = value_report(data)
        self.assertTrue(report["ranking"]["applied"])
        self.assertEqual(
            [t["page"] for t in report["tasks"]],
            [
                "https://example.com/c",  # lost 40 clicks
                "https://example.com/b",  # lost 20 clicks, prev key_events 50
                "https://example.com/a",  # lost 20 clicks, prev key_events 5
            ],
        )

    def test_opt_in_order_puts_unknown_events_after_known_for_equal_losses(self):
        data = _sample_data(order="business_context")
        del data["ga4"]["previous"]["pages"]["https://example.com/a"]
        del data["ga4"]["current"]["pages"]["https://example.com/a"]
        report = value_report(data)
        self.assertEqual(
            [t["page"] for t in report["tasks"]],
            [
                "https://example.com/c",
                "https://example.com/b",
                "https://example.com/a",
            ],
        )
        unmatched = report["tasks"][-1]["value"]["ga4"]
        self.assertFalse(unmatched["matched"])
        self.assertIsNone(unmatched["previous_sessions"])
        self.assertIsNone(unmatched["previous_key_events"])
        self.assertIsNone(unmatched["events_per_session_change"])
        self.assertEqual(report["summary"]["unmatched_gsc_pages"], 1)
        self.assertEqual(report["summary"]["matched_ga4_pages"], 2)

    def test_conversion_changes_and_traffic_up_events_down_flag(self):
        data = _sample_data()
        data["gsc"]["previous"]["rows"] = [
            {"keys": ["https://example.com/a"], "clicks": 100, "impressions": 1000},
            {"keys": ["https://example.com/b"], "clicks": 50, "impressions": 1000},
        ]
        data["gsc"]["current"]["rows"] = [
            {"keys": ["https://example.com/a"], "clicks": 130, "impressions": 1000},
            {"keys": ["https://example.com/b"], "clicks": 40, "impressions": 1000},
        ]
        data["ga4"]["previous"] = _ga4_export(
            "2026-10-01",
            "2026-10-28",
            [("/a", 100, 10), ("/b", 100, 10)],
        )
        data["ga4"]["current"] = _ga4_export(
            "2026-10-29",
            "2026-11-25",
            [("/a", 125, 5), ("/b", 80, 12)],
        )
        report = value_report(data)
        by_page = {t["page"]: t for t in report["tasks"]}

        a = by_page["https://example.com/a"]
        self.assertTrue(a["value"]["traffic_up_events_down"])
        self.assertEqual(a["value"]["traffic_up_events_down_sources"], ["gsc_clicks", "ga4_sessions"])
        self.assertAlmostEqual(a["value"]["ga4"]["previous_events_per_session"], 0.1)
        self.assertAlmostEqual(a["value"]["ga4"]["current_events_per_session"], 0.04)
        self.assertAlmostEqual(a["value"]["ga4"]["events_per_session_change"], -0.06)
        self.assertAlmostEqual(a["value"]["ga4"]["events_per_session_change_pp"], -6.0)
        self.assertAlmostEqual(a["value"]["ga4"]["events_per_session_change_pct"], -60.0)
        self.assertTrue(any(s["kind"] == "traffic_up_events_down" for s in a["signals"]))

        b = by_page["https://example.com/b"]
        self.assertFalse(b["value"]["traffic_up_events_down"])
        self.assertEqual(b["value"]["traffic_up_events_down_sources"], [])
        self.assertEqual(report["summary"]["traffic_up_events_down_count"], 1)

    def test_revenue_with_uniform_currency_and_tie_break(self):
        data = _sample_data(order="business_context")
        data["ga4"]["previous"] = _ga4_export(
            "2026-10-01",
            "2026-10-28",
            [("/a", 100, 10), ("/b", 100, 10), ("/c", 80, 1)],
            currency="USD",
            revenue_by_path={"/a": 200.0, "/b": 800.0, "/c": 50.0},
        )
        data["ga4"]["current"] = _ga4_export(
            "2026-10-29",
            "2026-11-25",
            [("/a", 80, 5), ("/b", 80, 5), ("/c", 40, 0)],
            currency="USD",
            revenue_by_path={"/a": 100.0, "/b": 500.0, "/c": 0.0},
        )
        report = value_report(data)
        self.assertEqual(report["checks"]["currency"]["status"], "aligned")
        self.assertTrue(report["ranking"]["revenue_used"])
        self.assertEqual(
            [t["page"] for t in report["tasks"]],
            ["https://example.com/c", "https://example.com/b", "https://example.com/a"],
        )
        rev_b = report["tasks"][1]["value"]["ga4"]
        self.assertEqual(rev_b["currency"], "USD")
        self.assertEqual(rev_b["revenue_change"], -300.0)
        self.assertEqual(rev_b["revenue_change_pct"], -37.5)
        self.assertEqual(rev_b["previous_revenue_per_session"], 8.0)

    def test_currency_mismatch_nulls_revenue_deltas_without_blocking_events(self):
        data = _sample_data(order="business_context")
        data["ga4"]["previous"] = _ga4_export(
            "2026-10-01",
            "2026-10-28",
            [("/a", 100, 5), ("/b", 100, 50), ("/c", 80, 1)],
            currency="USD",
            revenue_by_path={"/a": 100.0, "/b": 500.0, "/c": 10.0},
        )
        data["ga4"]["current"] = _ga4_export(
            "2026-10-29",
            "2026-11-25",
            [("/a", 80, 4), ("/b", 80, 40), ("/c", 40, 0)],
            currency="EUR",
            revenue_by_path={"/a": 90.0, "/b": 400.0, "/c": 0.0},
        )
        report = value_report(data)
        self.assertTrue(report["aligned"])
        self.assertEqual(report["checks"]["currency"]["status"], "mismatch")
        self.assertTrue(any(m["code"] == "currency_mismatch" for m in report["mismatches"]))
        self.assertTrue(report["ranking"]["applied"])
        self.assertFalse(report["ranking"]["revenue_used"])
        for task in report["tasks"]:
            self.assertIsNone(task["value"]["ga4"]["revenue_change"])
            self.assertIsNone(task["value"]["ga4"]["revenue_change_pct"])
            self.assertIsNone(task["value"]["ga4"]["currency"])

    def test_alignment_mismatches_flagged_and_block_context_ordering(self):
        data = _sample_data(order="business_context")
        data["gsc"]["timezone"] = "America/Los_Angeles"
        data["ga4"]["current"] = _ga4_export(
            "2026-10-30",
            "2026-11-25",
            [("/a", 80, 4), ("/b", 80, 40), ("/c", 40, 0)],
            origin="https://www.example.com",
            timezone="UTC",
            channel="Direct",
        )
        report = value_report(data)
        self.assertFalse(report["aligned"])
        codes = {m["code"] for m in report["mismatches"]}
        self.assertTrue({
            "period_dates_mismatch",
            "period_length_mismatch",
            "timezone_mismatch",
            "hostname_mismatch",
            "channel_mismatch",
        }.issubset(codes))
        self.assertFalse(report["ranking"]["applied"])
        self.assertEqual(report["ranking"]["reason"], "alignment_mismatch")
        for task in report["tasks"]:
            self.assertIsNone(task["value"]["traffic_up_events_down"])

    def test_unknown_timezone_and_coverage_reported_as_warnings_not_assumed(self):
        data = _sample_data(order="business_context")
        del data["gsc"]["timezone"]
        del data["gsc"]["coverage"]
        data["ga4"]["previous"] = analytics({
            "origin": "https://example.com",
            "start": "2026-10-01",
            "end": "2026-10-28",
            "rows": [("/a", 100, 5), ("/b", 100, 50), ("/c", 80, 1)],
        })
        data["ga4"]["current"] = analytics({
            "origin": "https://example.com",
            "start": "2026-10-29",
            "end": "2026-11-25",
            "rows": [("/a", 80, 4), ("/b", 80, 40), ("/c", 40, 0)],
        })
        report = value_report(data)
        self.assertTrue(report["aligned"])
        self.assertEqual(report["checks"]["timezone"]["status"], "unknown")
        self.assertIsNone(report["checks"]["timezone"]["gsc"])
        self.assertIsNone(report["checks"]["timezone"]["ga4"])
        self.assertIsNone(report["checks"]["coverage"]["gsc"]["complete"])
        self.assertIsNone(report["checks"]["coverage"]["ga4"]["complete"])
        warning_codes = {w["code"] for w in report["warnings"]}
        self.assertIn("timezone_unknown", warning_codes)
        self.assertIn("coverage_unknown", warning_codes)
        self.assertTrue(report["ranking"]["applied"])

    def test_coverage_incomplete_flags_and_skipped_paths(self):
        data = _sample_data()
        data["ga4"]["current"]["coverage"] = {
            "capped": True,
            "thresholded": True,
            "other": True,
            "timezone": "UTC",
        }
        data["ga4"]["current"]["skipped"] = 2
        report = value_report(data)
        issues = report["checks"]["coverage"]["ga4"]["issues"]
        for expected in ("current:capped", "current:thresholded", "current:other_row_loss", "current:skipped_paths"):
            self.assertIn(expected, issues)
        self.assertFalse(report["checks"]["coverage"]["ga4"]["complete"])

    def test_zero_denominators_and_missing_revenue_currency_stay_null(self):
        data = _sample_data()
        data["ga4"]["previous"] = _ga4_export(
            "2026-10-01",
            "2026-10-28",
            [("/a", 0, 0)],
            revenue_by_path={"/a": 50.0},
        )
        data["ga4"]["current"] = _ga4_export(
            "2026-10-29",
            "2026-11-25",
            [("/a", 10, 2)],
            revenue_by_path={"/a": 100.0},
        )
        report = value_report(data)
        a_ga4 = next(t for t in report["tasks"] if t["page"] == "https://example.com/a")["value"]["ga4"]
        self.assertIsNone(a_ga4["previous_events_per_session"])
        self.assertIsNone(a_ga4["events_per_session_change"])
        self.assertIsNone(a_ga4["sessions_change_pct"])
        self.assertIsNone(a_ga4["previous_revenue_per_session"])
        self.assertIsNone(a_ga4["revenue_change"])
        self.assertEqual(report["checks"]["currency"]["status"], "unknown")

    def test_rejects_query_attribution_and_invalid_values(self):
        bad_query_row = _sample_data()
        bad_query_row["gsc"]["previous"]["rows"] = [
            {"keys": ["shoes", "https://example.com/a"], "clicks": 10, "impressions": 100}
        ]
        with self.assertRaises(ValueError):
            value_report(bad_query_row)

        bad_query_key = _sample_data()
        bad_query_key["queries"] = []
        with self.assertRaises(ValueError):
            value_report(bad_query_key)

        bad_bool = _sample_data()
        bad_bool["gsc"]["previous"]["rows"][0]["clicks"] = True
        with self.assertRaises(ValueError):
            value_report(bad_bool)

        bad_nan = _sample_data()
        bad_nan["ga4"]["previous"]["pages"]["https://example.com/a"]["revenue"] = float("nan")
        with self.assertRaises(ValueError):
            value_report(bad_nan)

        bad_order = _sample_data(order="invalid")
        with self.assertRaises(ValueError):
            value_report(bad_order)


if __name__ == "__main__":
    unittest.main()
