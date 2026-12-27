"""Offline tests for gsc_performance (stage 570)."""

import json
import unittest

from gsc_performance import performance

URL = "https://example.org/blog/post"


def lhr(score=0.92, lcp=2100, cls=0.04, tbt=120, url=URL, ff="mobile", err=None):
    rep = {
        "finalDisplayedUrl": url,
        "configSettings": {"formFactor": ff},
        "categories": {"performance": {"score": score}},
        "audits": {
            "largest-contentful-paint": {"numericValue": lcp, "scoreDisplayMode": "numeric"},
            "cumulative-layout-shift": {"numericValue": cls, "scoreDisplayMode": "numeric"},
            "total-blocking-time": {"numericValue": tbt, "scoreDisplayMode": "numeric"},
        },
    }
    if err:
        rep["runtimeError"] = {"code": err, "message": "failed"}
    return rep


def crux(lcp=2200, cls="0.06", inp=150, url=URL, origin=None, ff="PHONE"):
    key = {"formFactor": ff, ("origin" if origin else "url"): origin or url}
    return {
        "record": {
            "key": key,
            "metrics": {
                "largest_contentful_paint": {"percentiles": {"p75": lcp}},
                "cumulative_layout_shift": {"percentiles": {"p75": cls}},
                "interaction_to_next_paint": {"percentiles": {"p75": inp}},
            },
            "collectionPeriod": {
                "firstDate": {"year": 2026, "month": 1, "day": 1},
                "lastDate": {"year": 2026, "month": 1, "day": 28},
            },
        }
    }


class PerformanceTests(unittest.TestCase):
    def test_median_and_separation(self):
        res = performance(
            {
                "commit": "abc1234",
                "entries": [
                    {
                        "url": URL,
                        "form_factor": "mobile",
                        "base": {
                            "lighthouse": [
                                lhr(0.90, 2000, 0.02, 100),
                                lhr(0.94, 2400, 0.08, 180),
                                lhr(0.92, 2200, 0.04, 120),
                            ],
                            "crux": crux(2100, "0.05", 140),
                        },
                        "current": {
                            "lighthouse": [
                                lhr(0.91, 2100, 0.05, 130),
                                lhr(err="ERRORED_DOCUMENT_REQUEST"),
                                lhr(0.93, 2300, 0.05, 150),
                            ],
                            "crux": crux(2200, "0.06", 150),
                        },
                    }
                ],
            }
        )
        entry = res["entries"][0]
        self.assertEqual(res["gate"]["exit_code"], 0)
        self.assertEqual(entry["base"]["lab"]["score"], 92.0)
        self.assertEqual(entry["current"]["lab"]["lcp_ms"], 2200.0)
        self.assertEqual(entry["current"]["lab"]["valid_runs"], 2)
        self.assertNotIn("inp_ms", entry["current"]["lab"])
        self.assertNotIn("tbt_ms", entry["current"]["field"])
        self.assertEqual(entry["current"]["field"]["cls"], 0.06)
        self.assertEqual(entry["current"]["field"]["collection_period"]["first"], "2026-01-01")
        self.assertTrue({"current_lab_partial_error", "current_lab_low_runs"} <= set(entry["caveats"]))
        json.dumps(res, allow_nan=False)

    def test_budgets_regressions_and_modes(self):
        data = {
            "mode": "strict",
            "budgets": {
                "default": {
                    "lab": {"score_min": 90, "lcp_ms": 2500, "cls": 0.1, "tbt_ms": 200},
                    "field": {"lcp_ms": 2500, "cls": 0.1, "inp_ms": 200},
                },
                "article": {"lab": {"lcp_ms": 2600, "tbt_ms": None}},
            },
            "entries": [
                {
                    "url": URL,
                    "form_factor": "mobile",
                    "template": "article",
                    "base": {"lighthouse": lhr(0.95, 2000, 0.02, 100), "crux": crux(1800, "0.02", 120)},
                    "current": {
                        "lighthouse": lhr(0.88, 2700, 0.02, 900),
                        "crux": crux(1900, "0.02", 240),
                    },
                }
            ],
        }
        res = performance(data)
        kinds = {(f["source"], f["kind"], f["metric"]) for f in res["entries"][0]["findings"]}
        self.assertTrue(
            {
                ("lab", "budget", "score"),
                ("lab", "budget", "lcp_ms"),
                ("lab", "regression", "tbt_ms"),
                ("field", "budget", "inp_ms"),
                ("field", "regression", "inp_ms"),
            }
            <= kinds
        )
        self.assertNotIn(("lab", "budget", "tbt_ms"), kinds)
        self.assertEqual(res["gate"]["exit_code"], 1)
        adv = performance(dict(data, mode="advisory"))
        self.assertEqual((adv["blocking"], adv["gate"]["exit_code"]), (0, 0))
        self.assertGreater(adv["gate"]["would_block"], 0)

    def test_zero_values_and_boundary_precision(self):
        res = performance(
            {
                "entries": [
                    {
                        "url": URL,
                        "form_factor": "desktop",
                        "base": {"lighthouse": lhr(0.95, 1000, 0.0, 0, ff="desktop")},
                        "current": {"lighthouse": lhr(0.90, 1250, 0.05, 50, ff="desktop")},
                    }
                ]
            }
        )
        entry = res["entries"][0]
        self.assertEqual((entry["base"]["lab"]["cls"], entry["base"]["lab"]["tbt_ms"]), (0.0, 0.0))
        self.assertEqual(entry["findings"], [])
        self.assertTrue({"base_field_missing", "current_field_missing"} <= set(entry["caveats"]))

    def test_missing_errors_origin_fallback_and_mismatches(self):
        res = performance(
            {
                "entries": [
                    {
                        "url": URL,
                        "form_factor": "mobile",
                        "base": {
                            "lighthouse": lhr(0.92),
                            "crux": crux(url=URL, ff="DESKTOP"),
                            "field_samples": 40,
                        },
                        "current": {
                            "lighthouse": lhr(err="TIMEOUT"),
                            "crux": {
                                "error": {"code": 404, "status": "NOT_FOUND", "message": "not found"}
                            },
                        },
                    },
                    {
                        "url": "https://example.org/new",
                        "form_factor": "mobile",
                        "current": {"crux": crux(origin="https://example.org", cls="bad", inp=180)},
                    },
                ]
            }
        )
        first, second = res["entries"]
        self.assertEqual(res["summary"]["lab_errors"], 1)
        self.assertTrue(
            {
                "current_lab_all_failed",
                "current_crux_not_found",
                "base_field_form_factor_mismatch",
                "base_field_low_sample",
            }
            <= set(first["caveats"])
        )
        self.assertIsNone(first["current"]["lab"]["score"])
        self.assertIsNone(first["current"]["field"]["lcp_ms"])
        self.assertTrue(
            {"current_field_origin_fallback", "current_field_cls_missing"} <= set(second["caveats"])
        )
        self.assertEqual(second["current"]["field"]["inp_ms"], 180.0)

    def test_scope_mismatch_and_validation(self):
        res = performance(
            {
                "entries": [
                    {
                        "url": URL,
                        "form_factor": "mobile",
                        "base": {"crux": crux(origin="https://example.org")},
                        "current": {"crux": crux(url=URL, inp=300)},
                    }
                ]
            }
        )
        self.assertIn("field_scope_mismatch", res["entries"][0]["caveats"])
        self.assertEqual(res["entries"][0]["deltas"]["field"], {})
        for bad in (
            {"entries": []},
            {"commit": "BAD", "entries": [{"url": URL, "form_factor": "mobile"}]},
            {"mode": "nope", "entries": [{"url": URL, "form_factor": "mobile"}]},
            {
                "budgets": {"default": {"lab": {"lcp": 2000}}},
                "entries": [{"url": URL, "form_factor": "mobile"}],
            },
            {"entries": [{"url": "ftp://example.org/", "form_factor": "mobile"}]},
            {"entries": [{"url": URL, "form_factor": "mobile"}] * 2},
            {"entries": [{"url": URL, "form_factor": "mobile", "current": {"field_samples": True}}]},
        ):
            with self.assertRaises(ValueError):
                performance(bad)
