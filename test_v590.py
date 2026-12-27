"""Offline tests for guarded generative AI visibility reporting (stage 590)."""

import unittest
from gsc_visibility import AI_DATA_START, visibility


def _scope(start="2026-06-01", end="2026-06-14", clicks=100, impressions=2000, **extra):
    return {
        "start": start,
        "end": end,
        "search_type": "web",
        "data_state": "final",
        "aggregation": "byProperty",
        "filters": {"countries": ["USA"], "devices": ["mobile"]},
        "dimensions": [],
        "clicks": clicks,
        "impressions": impressions,
        "capped": False,
        **extra,
    }


def _payload(cur_overall=None, cur_ai=None, prev_overall=None, prev_ai=None, **extra):
    periods = {
        "current": {
            "overall": cur_overall or _scope(),
            "generativeAi": cur_ai or _scope(clicks=20, impressions=500),
        }
    }
    if prev_overall is not None or prev_ai is not None:
        periods["previous"] = {"overall": prev_overall, "generativeAi": prev_ai}
    return {
        "site_url": "https://example.com/",
        "settled_through": "2026-06-15",
        "periods": periods,
        **extra,
    }


class VisibilityTests(unittest.TestCase):
    def test_reported_shares_trends_and_limits(self):
        out = visibility(
            _payload(
                cur_overall=_scope("2026-06-15", "2026-06-28", 120, 2400),
                cur_ai=_scope("2026-06-15", "2026-06-28", 30, 600, position=2.1),
                prev_overall=_scope("2026-06-01", "2026-06-14", 100, 2000),
                prev_ai=_scope("2026-06-01", "2026-06-14", 20, 400),
                settled_through="2026-06-30",
            )
        )
        self.assertEqual(out["status"], "reported")
        cur = out["periods"]["current"]
        self.assertEqual(cur["traditional"], {"clicks": 90, "impressions": 1800, "ctr": 0.05})
        self.assertEqual(cur["ai_share"], {"clicks": 0.25, "impressions": 0.25})
        self.assertIn("ai_position_ignored", cur["caveats"])
        self.assertEqual(out["trends"]["traditional"]["clicks_diff"], 10)
        self.assertEqual(out["trends"]["generativeAi"]["clicks_pct"], 50.0)
        self.assertEqual(out["trends"]["ai_share_delta_pp"], {"clicks_pp": 5.0, "impressions_pp": 5.0})
        self.assertEqual(out["limitations"]["distinct_ai_surfaces"], "unavailable")
        self.assertIsNone(out["limitations"]["visibility_score"])
        self.assertIsNone(out["limitations"]["ai_positions"])
        self.assertFalse(out["limitations"]["citations_inferred_from_gsc"])

    def test_misaligned_and_incompatible_denominators_are_guarded(self):
        cases = [
            ("period_misaligned", _scope("2026-06-02", "2026-06-14", 10, 100)),
            ("aggregation_mismatch", _scope(clicks=10, impressions=100, aggregation="byPage")),
            ("filters_mismatch", _scope(clicks=10, impressions=100, filters={"countries": ["gbr"]})),
            ("data_state_mismatch", _scope(clicks=10, impressions=100, data_state="all")),
            ("ai_exceeds_overall", _scope(clicks=150, impressions=500)),
            ("capped_scope", _scope(clicks=10, impressions=100, capped=True)),
            ("missing_metrics", _scope(clicks=None, impressions=100)),
        ]
        for expected, ai in cases:
            with self.subTest(expected=expected):
                out = visibility(_payload(cur_ai=ai))
                self.assertEqual(out["status"], "guarded")
                self.assertIn(expected, out["periods"]["current"]["guards"])
                self.assertIsNone(out["periods"]["current"]["ai_share"])
                self.assertIsNone(out["periods"]["current"]["traditional"])

    def test_zero_denominator_and_pre_ai_start(self):
        zero = visibility(
            _payload(
                cur_overall=_scope(clicks=0, impressions=0), cur_ai=_scope(clicks=0, impressions=0)
            )
        )
        self.assertEqual(zero["periods"]["current"]["ai_share"], {"clicks": None, "impressions": None})
        early = visibility(
            _payload(
                cur_overall=_scope("2026-05-10", "2026-05-23", 100, 1000),
                cur_ai=_scope("2026-05-10", "2026-05-23", 5, 50),
            )
        )
        self.assertIn("pre_ai_data_start", early["periods"]["current"]["guards"])
        self.assertEqual(early["limitations"]["ai_data_start"], AI_DATA_START)
        self.assertIsNone(early["periods"]["current"]["ai_share"])

    def test_unequal_period_lengths_and_settlement_guard(self):
        out = visibility(
            _payload(
                cur_overall=_scope("2026-06-15", "2026-06-21", 70, 700),
                cur_ai=_scope("2026-06-15", "2026-06-21", 14, 140),
                prev_overall=_scope("2026-06-01", "2026-06-14", 140, 1400),
                prev_ai=_scope("2026-06-01", "2026-06-14", 28, 280),
                settled_through="2026-06-30",
            )
        )
        self.assertIn("unequal_period_lengths", out["trends"]["overall"]["caveats"])
        self.assertEqual(out["trends"]["overall"]["per_day_clicks_pct"], 0.0)
        unsettled = visibility(
            _payload(
                cur_overall=_scope("2026-06-15", "2026-06-28", 100, 1000, data_state="all"),
                cur_ai=_scope("2026-06-15", "2026-06-28", 10, 100, data_state="all"),
                prev_overall=_scope("2026-06-01", "2026-06-14", 100, 1000, data_state="all"),
                prev_ai=_scope("2026-06-01", "2026-06-14", 10, 100, data_state="all"),
                settled_through="2026-06-20",
            )
        )
        self.assertFalse(unsettled["trends"]["overall"]["comparable"])
        self.assertIn("unequal_settlement", unsettled["trends"]["overall"]["guards"])

    def test_google_ai_scope_restrictions_and_invalid_inputs_raise(self):
        for bad in (
            {"search_type": "news"},
            {"dimensions": ["query"]},
            {"filters": {"query": "seo"}},
            {"start": "2026-06-14", "end": "2026-06-01"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                visibility(_payload(cur_ai=_scope(clicks=10, impressions=100, **bad)))
        with self.assertRaises(ValueError):
            visibility(
                _payload(
                    referrals=[
                        {
                            "source": "chatgpt.com",
                            "start": "2026-06-01",
                            "end": "2026-06-14",
                            "visits": 1,
                        }
                    ]
                    * 2
                )
            )

    def test_independent_citations_referrals_and_content_hints(self):
        out = visibility(
            _payload(
                citations=[
                    {
                        "source": "Perplexity",
                        "observed_on": "2026-06-14",
                        "prompt_count": 10,
                        "cited_count": 3,
                    }
                ],
                referrals=[
                    {
                        "source": "ChatGPT.com",
                        "start": "2026-06-01",
                        "end": "2026-06-10",
                        "visits": 42,
                        "key_events": 2,
                    }
                ],
                content=[
                    {
                        "url": "https://example.com/a",
                        "last_modified": "2025-01-01",
                        "word_count": 150,
                        "has_author": False,
                        "has_primary_sources": True,
                        "has_structured_data": False,
                    },
                    {"url": "https://example.com/b"},
                ],
            )
        )
        self.assertFalse(out["citations"]["derived_from_gsc"])
        self.assertEqual(out["citations"]["by_source"][0]["citation_rate"], 0.3)
        self.assertEqual(out["referrals"]["total_visits"], 42)
        self.assertIn("referral_window_differs_from_gsc_current", out["referrals"]["caveats"])
        self.assertEqual(
            out["content"]["items"][0]["hints"],
            [
                "stale_content",
                "thin_content_hint",
                "missing_author_attribution",
                "missing_structured_data",
            ],
        )
        self.assertEqual(out["content"]["items"][1]["hints"], ["missing_freshness_date"])

    def test_missing_optional_inputs_not_fabricated(self):
        out = visibility(_payload())
        self.assertFalse(out["citations"]["provided"])
        self.assertEqual(out["citations"]["by_source"], [])
        self.assertFalse(out["referrals"]["provided"])
        self.assertIsNone(out["referrals"]["total_visits"])
        both_bad = visibility(
            _payload(
                cur_overall=_scope("2026-06-15", "2026-06-28", 120, 1200),
                cur_ai=_scope("2026-06-15", "2026-06-28", 150, 100),
                prev_overall=_scope("2026-06-01", "2026-06-14", 100, 1000),
                prev_ai=_scope("2026-06-01", "2026-06-14", 120, 100),
            )
        )
        self.assertFalse(both_bad["trends"]["traditional"]["comparable"])
        self.assertIn("incompatible_denominators", both_bad["trends"]["traditional"]["guards"])
        self.assertFalse(out["content"]["provided"])


if __name__ == "__main__":
    unittest.main()
