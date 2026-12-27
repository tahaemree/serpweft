"""Offline unit tests for gsc_competition (SerpWeft stage 580)."""

import json
import unittest

from gsc_competition import competition


def _exp(
    provider,
    source,
    *,
    as_of="2026-12-20",
    locale="en-US",
    device="desktop",
    cost_usd=1.0,
    credits=10,
    keywords=(),
    backlinks=(),
    authorized=True,
):
    return {
        "provider": provider,
        "source": source,
        "as_of": as_of,
        "locale": locale,
        "device": device,
        "authorized": authorized,
        "cost_usd": cost_usd,
        "credits": credits,
        "keywords": list(keywords),
        "backlinks": list(backlinks),
    }


class TestCompetition(unittest.TestCase):
    def test_no_exports_returns_empty_report(self):
        out = competition({"own_domain": "example.com"})
        self.assertEqual(out["status"], "no_exports")
        self.assertEqual(out["findings"], [])
        self.assertEqual(out["backlink_overlap"], {"overlap": 0, "gap": 0, "own_only": 0})
        json.dumps(out, allow_nan=False)

    def test_multi_provider_mapping_gaps_lost_intent_and_backlinks(self):
        d4s = _exp(
            "dataforseo",
            "d4s-serp",
            as_of="2026-12-19",
            keywords=[
                {
                    "keyword_data": {
                        "keyword": "cloud backup pricing",
                        "keyword_info": {"search_volume": 2400},
                        "keyword_properties": {"keyword_difficulty": 35},
                        "search_intent_info": {"main_intent": "commercial"},
                    },
                    "ranked_serp_element": {
                        "serp_item_types": ["featured_snippet", "people_also_ask"],
                        "serp_item": {
                            "rank_absolute": 2,
                            "domain": "rival1.com",
                            "url": "https://rival1.com/pricing?utm=1#top",
                        },
                    },
                },
            ],
            backlinks=[
                {
                    "domain_from": "shared.org",
                    "domain_to": "example.com",
                    "domain_from_rank": 60,
                    "dofollow": True,
                },
                {
                    "domain_from": "shared.org",
                    "domain_to": "rival1.com",
                    "domain_from_rank": 60,
                    "dofollow": True,
                },
            ],
        )
        ahrefs = _exp(
            "ahrefs",
            "ahrefs-kw",
            as_of="2026-12-20",
            keywords=[
                {
                    "Keyword": "backup checklist",
                    "Current position": 14,
                    "Previous position": 4,
                    "Volume": 1200,
                    "KD": 22,
                    "Current URL": "https://example.com/checklist",
                    "Target": "example.com",
                    "Intent": "",
                    "Informational": True,
                },
                {
                    "Keyword": "backup checklist",
                    "Current position": 3,
                    "Volume": 1200,
                    "Target": "rival1.com",
                    "SERP features": "Featured snippet, Video",
                },
            ],
            backlinks=[
                {
                    "Referring domain": "gapblog.io",
                    "Target": "rival1.com",
                    "Domain rating": 72,
                    "Type": "dofollow",
                },
                {
                    "Referring domain": "ownonly.net",
                    "Target": "example.com",
                    "Domain rating": 40,
                    "Type": "nofollow",
                },
            ],
        )
        semrush = _exp(
            "semrush",
            "semrush-gap",
            as_of="2026-12-21",
            keywords=[
                {
                    "Keyword": "enterprise backup",
                    "Position": 8,
                    "Search Volume": 900,
                    "Keyword Difficulty": 40,
                    "Intent": "T",
                    "Domain": "example.com",
                },
                {
                    "Keyword": "enterprise backup",
                    "Position": 2,
                    "Search Volume": 900,
                    "Intent": "T",
                    "Domain": "rival2.com",
                    "SERP Features": "Local pack",
                },
            ],
            backlinks=[
                {
                    "Domain": "gapblog.io",
                    "Target": "rival2.com",
                    "Authority Score": 78,
                    "Nofollow": False,
                },
                {"Domain": "gone.org", "Target": "rival1.com", "Authority Score": 90, "Lost": True},
            ],
        )
        out = competition(
            {"own_domain": "www.example.com", "as_of": "2026-12-25", "exports": [d4s, ahrefs, semrush]}
        )
        self.assertEqual(out["status"], "reported")
        by_target = {f["target"]: f for f in out["findings"]}
        self.assertEqual(by_target["cloud backup pricing"]["kind"], "content_gap")
        self.assertEqual(by_target["cloud backup pricing"]["intent"], "commercial")
        self.assertEqual(by_target["backup checklist"]["kind"], "lost_keyword")
        self.assertEqual(by_target["backup checklist"]["intent"], "informational")
        self.assertEqual(by_target["enterprise backup"]["kind"], "keyword_gap")
        self.assertEqual(by_target["gapblog.io"]["kind"], "backlink_gap")
        self.assertEqual(by_target["gapblog.io"]["competitors"], ["rival1.com", "rival2.com"])
        self.assertEqual(out["backlink_overlap"], {"overlap": 1, "gap": 1, "own_only": 1})
        self.assertIn("mixed_providers", out["warnings"])
        self.assertEqual(out["intent_summary"]["commercial"]["count"], 1)
        self.assertIn("featured_snippet", out["serp_features"])
        json.dumps(out, allow_nan=False)

    def test_budget_controls_and_truncation(self):
        over = competition(
            {
                "own_domain": "example.com",
                "budget": {"max_cost_usd": 2.0, "max_credits": 100},
                "exports": [_exp("ahrefs", "s1", cost_usd=3.5, credits=20)],
            }
        )
        self.assertEqual(over["status"], "budget_exceeded")
        self.assertEqual(over["findings"], [])
        self.assertEqual(over["budget"]["exceeded"], ["cost_usd"])

        kws = [
            {"Keyword": f"kw {i}", "Position": 2, "Volume": 100 + i, "Domain": "rival.com"}
            for i in range(5)
        ]
        bounded = competition(
            {
                "own_domain": "example.com",
                "budget": {"max_findings": 2},
                "exports": [_exp("semrush", "s2", keywords=kws)],
            }
        )
        self.assertEqual(bounded["summary"]["total_candidates"], 5)
        self.assertEqual(bounded["summary"]["returned_findings"], 2)
        self.assertTrue(bounded["summary"]["truncated"])

    def test_provenance_warnings_and_untrusted_url_skipping(self):
        e1 = _exp(
            "ahrefs",
            "a1",
            as_of="2026-10-01",
            locale="en-US",
            device="desktop",
            cost_usd=None,
            credits=None,
            keywords=[
                {"Keyword": "good kw", "Position": 3, "Volume": 500, "URL": "https://rival.com/p"},
                {"Keyword": "bad url", "Position": 1, "Volume": 500, "URL": "javascript:alert(1)"},
            ],
        )
        e2 = _exp(
            "ahrefs",
            "a2",
            as_of="2026-12-20",
            locale="tr-TR",
            device="mobile",
            cost_usd=None,
            credits=None,
            keywords=[],
        )
        out = competition({"own_domain": "example.com", "as_of": "2026-12-25", "exports": [e1, e2]})
        for code in ("mixed_locale", "mixed_device", "date_spread", "stale_export", "cost_unreported"):
            self.assertIn(code, out["warnings"])
        self.assertTrue(any(w.startswith("skipped_urls:") for w in out["warnings"]))
        self.assertEqual([f["target"] for f in out["findings"]], ["good kw"])

    def test_validation_errors(self):
        for bad in (
            {"own_domain": "https://example.com/path"},
            {"own_domain": "example.com", "exports": [_exp("ahrefs", "s", authorized=False)]},
            {"own_domain": "example.com", "exports": [_exp("unknown", "s")]},
            {"own_domain": "example.com", "exports": [_exp("semrush", "s", device="smartwatch")]},
            {"own_domain": "example.com", "exports": [_exp("semrush", "s", cost_usd=-1)]},
            {"own_domain": "example.com", "budget": {"max_cost_usd": float("nan")}},
            {"own_domain": "example.com", "budget": {"max_rows": True}},
            {"own_domain": "example.com", "exports": [{**_exp("semrush", "s"), "keywords": 42}]},
        ):
            with self.assertRaises(ValueError):
                competition(bad)


if __name__ == "__main__":
    unittest.main()
