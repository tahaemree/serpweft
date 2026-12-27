"""Offline unit tests for stage 501 cohort measurement semantics."""
import json
import math
import random
import unittest

import gsc_ops


def _make_study(row_pairs, *, overlap=False, days=14, commit="deadbee", **extra):
    pairs = []
    pages = {}
    for idx, (treated, control) in enumerate(row_pairs):
        t_url = f"/t-{idx}"
        c_url = f"/c-{idx}"
        pairs.append([t_url, c_url])
        if treated is not ...:
            pages[t_url] = treated
        if control is not ...:
            pages[c_url] = control
    data = {"commit": commit, "days": days, "pairs": pairs, "pages": pages}
    if overlap is not ...:
        data["overlap"] = overlap
    data.update(extra)
    return data


class CohortV501Tests(unittest.TestCase):
    def test_default_primary_relative_unequal_base_same_growth_no_winner(self):
        study = _make_study([([200, 200, 220], [100, 100, 110])] * 10)
        report = gsc_ops.cohort(study)
        json.dumps(report, allow_nan=False)

        self.assertEqual(report["commit"], "deadbee")
        self.assertEqual(report["days"], 14)
        self.assertEqual(report["pairs"], 10)
        self.assertEqual(report["primary_metric"], "relative")
        self.assertEqual(report["overlap_status"], "clear")
        self.assertEqual(report["status"], "inconclusive")
        self.assertEqual(report["reasons"], ["interval_includes_zero"])
        self.assertEqual(report["eligible_pairs"], 10)
        self.assertEqual(report["excluded_pairs"], 0)
        self.assertEqual(report["excluded_reasons"], {})
        self.assertEqual(
            report["missing"],
            {"pairs": 0, "missing_pages": 0, "incomplete_windows": 0},
        )
        # Legacy absolute fields preserved unchanged.
        self.assertEqual(report["clicks_per_pair"], 10.0)
        self.assertEqual(report["bootstrap95"], [10.0, 10.0])
        self.assertEqual(
            report["metrics"]["relative"],
            {
                "effect": 0.0,
                "bootstrap95": [0.0, 0.0],
                "status": "inconclusive",
                "unit": "percentage_points",
            },
        )
        self.assertEqual(
            report["metrics"]["absolute"],
            {
                "effect": 10.0,
                "bootstrap95": [10.0, 10.0],
                "status": "positive",
                "unit": "clicks_per_pair",
            },
        )
        self.assertTrue(report["sensitivity"]["screening_passed"])
        self.assertFalse(report["sensitivity"]["metrics_agree"])
        self.assertEqual(report["sensitivity"]["baseline_ratio_max"], 2.0)
        self.assertTrue(report["sensitivity"]["leave_one_out_crosses_zero"])

    def test_vice_versa_equal_bases_negative_and_exact_ratio_no_winner(self):
        cases = [
            (([100, 100, 110], [200, 200, 220]), -10.0, "negative", False, 2.0),
            (([100, 100, 110], [100, 100, 110]), 0.0, "inconclusive", True, 1.0),
            (([200, 200, 220], [200, 200, 220]), 0.0, "inconclusive", True, 1.0),
            (([200, 200, 180], [100, 100, 90]), -10.0, "negative", False, 2.0),
            # Both grow by +1/7 exactly; integer numerator keeps rel diff at 0.0.
            (([210, 210, 240], [350, 350, 400]), -20.0, "negative", False, 350 / 210),
        ]
        for pair, abs_eff, abs_status, agree, max_ratio in cases:
            with self.subTest(pair=pair):
                report = gsc_ops.cohort(_make_study([pair] * 10))
                self.assertEqual(report["status"], "inconclusive")
                self.assertEqual(report["reasons"], ["interval_includes_zero"])
                self.assertEqual(report["metrics"]["relative"]["effect"], 0.0)
                self.assertEqual(report["metrics"]["relative"]["bootstrap95"], [0.0, 0.0])
                self.assertEqual(report["metrics"]["relative"]["status"], "inconclusive")
                self.assertEqual(report["clicks_per_pair"], abs_eff)
                self.assertEqual(report["bootstrap95"], [abs_eff, abs_eff])
                self.assertEqual(report["metrics"]["absolute"]["status"], abs_status)
                self.assertEqual(report["sensitivity"]["metrics_agree"], agree)
                self.assertAlmostEqual(
                    report["sensitivity"]["baseline_ratio_max"], max_ratio
                )

    def test_predeclared_absolute_metric_and_validation(self):
        unequal = _make_study(
            [([200, 200, 220], [100, 100, 110])] * 10,
            primary_metric="absolute",
        )
        report = gsc_ops.cohort(unequal)
        self.assertEqual(report["primary_metric"], "absolute")
        self.assertEqual(report["status"], "positive")
        self.assertEqual(report["reasons"], [])
        self.assertEqual(report["metrics"]["relative"]["status"], "inconclusive")
        self.assertEqual(report["metrics"]["absolute"]["status"], "positive")
        self.assertFalse(report["sensitivity"]["metrics_agree"])
        self.assertFalse(report["sensitivity"]["leave_one_out_crosses_zero"])

        equal = _make_study(
            [([100, 100, 110], [100, 100, 110])] * 10,
            primary_metric="absolute",
        )
        eq_report = gsc_ops.cohort(equal)
        self.assertEqual(eq_report["status"], "inconclusive")
        self.assertEqual(eq_report["reasons"], ["interval_includes_zero"])

        for bad_metric in (None, "", "clicks", "relative_pp", 123, True):
            with self.subTest(primary_metric=bad_metric):
                study = _make_study(
                    [([90, 100, 120], [90, 100, 107])] * 10,
                    primary_metric=bad_metric,
                )
                with self.assertRaises(ValueError):
                    gsc_ops.cohort(study)

        for bad_days in (True, 14.0, 30):
            with self.subTest(days=bad_days):
                study = _make_study([([90, 100, 120], [90, 100, 107])] * 10, days=bad_days)
                with self.assertRaises(ValueError):
                    gsc_ops.cohort(study)

    def test_paired_bootstrap_matches_legacy_and_directional_effects(self):
        pos = gsc_ops.cohort(_make_study([([90, 100, 120], [90, 100, 107])] * 10))
        self.assertEqual(pos["status"], "positive")
        self.assertEqual(pos["reasons"], [])
        self.assertEqual(pos["clicks_per_pair"], 13.0)
        self.assertEqual(pos["bootstrap95"], [13.0, 13.0])
        self.assertEqual(pos["metrics"]["relative"]["effect"], 13.0)
        self.assertEqual(pos["metrics"]["relative"]["bootstrap95"], [13.0, 13.0])
        self.assertTrue(pos["sensitivity"]["metrics_agree"])
        self.assertFalse(pos["sensitivity"]["leave_one_out_crosses_zero"])

        neg = gsc_ops.cohort(_make_study([([90, 100, 107], [90, 100, 120])] * 10))
        self.assertEqual(neg["status"], "negative")
        self.assertEqual(neg["reasons"], [])
        self.assertEqual(neg["clicks_per_pair"], -13.0)
        self.assertEqual(neg["bootstrap95"], [-13.0, -13.0])
        self.assertEqual(neg["metrics"]["relative"]["effect"], -13.0)
        self.assertEqual(neg["metrics"]["relative"]["bootstrap95"], [-13.0, -13.0])
        self.assertTrue(neg["sensitivity"]["metrics_agree"])
        self.assertFalse(neg["sensitivity"]["leave_one_out_crosses_zero"])

        # Verify paired bootstrap resamples match legacy RNG order bit-for-bit.
        mixed_pairs = [
            ([100, 100, 105 + i], [100, 100, 100 + (i % 3)])
            for i in range(10)
        ] + [
            ([200, 200, 224], [100, 100, 102]),
            ([100, 100, 108], [200, 200, 210]),
        ]
        report = gsc_ops.cohort(_make_study(mixed_pairs))
        abs_diffs = [(c - b) - (z - y) for (_, b, c), (_, y, z) in mixed_pairs]
        rel_diffs = [
            100.0 * ((c - b) * y - (z - y) * b) / (b * y)
            for (_, b, c), (_, y, z) in mixed_pairs
        ]
        n = len(mixed_pairs)
        rng = random.Random(42)
        abs_s = []
        rel_s = []
        for _ in range(2000):
            picked = rng.choices(range(n), k=n)
            abs_s.append(sum(abs_diffs[i] for i in picked) / n)
            rel_s.append(math.fsum(rel_diffs[i] for i in picked) / n)
        abs_s.sort()
        rel_s.sort()
        self.assertEqual(report["bootstrap95"], [abs_s[49], abs_s[1949]])
        self.assertEqual(report["metrics"]["absolute"]["bootstrap95"], [abs_s[49], abs_s[1949]])
        self.assertEqual(report["metrics"]["relative"]["bootstrap95"], [rel_s[49], rel_s[1949]])

    def test_sensitivity_exposes_single_outlier(self):
        rows = [([100, 100, 100], [100, 100, 100])] * 9
        rows.append(([100, 100, 200], [100, 100, 100]))
        report = gsc_ops.cohort(_make_study(rows))
        self.assertEqual(report["status"], "inconclusive")
        rel = report["sensitivity"]["relative"]
        self.assertEqual(rel["eligible_mean"], 10.0)
        self.assertEqual(rel["eligible_median"], 0.0)
        self.assertEqual(rel["eligible_trimmed_mean"], 0.0)
        self.assertEqual(rel["eligible_leave_one_out"][0], 0.0)
        self.assertAlmostEqual(rel["eligible_leave_one_out"][1], 100.0 / 9)
        self.assertTrue(report["sensitivity"]["leave_one_out_crosses_zero"])

    def test_excluded_counts_reasons_zero_baseline_and_shift(self):
        rows = [([90, 100, 120], [90, 100, 107])] * 10
        # Triggers low_volume, pretrend (abs(0 - 1) > 0.1) and poor_match (100 > 0).
        rows.append(([0, 0, 10], [100, 100, 100]))
        # Triggers pretrend only (abs(1.3 - 1.0) > 0.1).
        rows.append(([100, 130, 130], [100, 100, 100]))

        report = gsc_ops.cohort(_make_study(rows))
        json.dumps(report, allow_nan=False)

        self.assertEqual(report["status"], "inconclusive")
        self.assertEqual(report["reasons"], ["low_volume", "poor_match", "pretrend"])
        self.assertEqual(report["pairs"], 12)
        self.assertEqual(report["eligible_pairs"], 10)
        self.assertEqual(report["excluded_pairs"], 2)
        self.assertEqual(
            report["excluded_reasons"],
            {"low_volume": 1, "poor_match": 1, "pretrend": 2},
        )
        self.assertNotIn("clicks_per_pair", report)
        self.assertNotIn("bootstrap95", report)
        self.assertNotIn("metrics", report)

        sens = report["sensitivity"]
        self.assertFalse(sens["screening_passed"])
        self.assertEqual(sens["eligible_pairs"], 10)
        self.assertEqual(sens["complete_pairs"], 12)
        self.assertEqual(sens["complete_relative_pairs"], 11)
        self.assertEqual(sens["zero_baseline_pairs"], 1)
        self.assertAlmostEqual(sens["baseline_ratio_max"], 1.3)
        self.assertEqual(sens["absolute"]["eligible_mean"], 13.0)
        self.assertAlmostEqual(sens["absolute"]["complete_mean"], 140.0 / 12)
        self.assertAlmostEqual(sens["absolute"]["exclusion_shift"], 13.0 - 140.0 / 12)
        self.assertEqual(sens["relative"]["eligible_mean"], 13.0)
        self.assertAlmostEqual(sens["relative"]["complete_mean"], 130.0 / 11)
        self.assertAlmostEqual(sens["relative"]["exclusion_shift"], 13.0 - 130.0 / 11)

    def test_missing_window_breakdown_and_small_sample(self):
        rows = [([90, 100, 120], [90, 100, 107])] * 7
        rows.append((..., [90, 100, 107]))  # 1 absent page
        rows.append((None, [100, 100]))  # 1 null row + 1 short row
        rows.append(([100, None, 120], [100, 100, "not-an-int"]))  # short-circuits on missing

        report = gsc_ops.cohort(_make_study(rows))
        self.assertEqual(report["status"], "inconclusive")
        self.assertEqual(report["reasons"], ["missing_window"])
        self.assertEqual(report["eligible_pairs"], 7)
        self.assertEqual(report["excluded_pairs"], 3)
        self.assertEqual(report["excluded_reasons"], {"missing_window": 3})
        self.assertEqual(
            report["missing"],
            {"pairs": 3, "missing_pages": 2, "incomplete_windows": 2},
        )
        self.assertFalse(report["sensitivity"]["screening_passed"])
        self.assertEqual(report["sensitivity"]["complete_pairs"], 7)
        self.assertNotIn("clicks_per_pair", report)
        self.assertNotIn("bootstrap95", report)
        self.assertNotIn("metrics", report)

        small = gsc_ops.cohort(
            {
                "commit": "deadbee",
                "days": 14,
                "overlap": False,
                "pairs": [["/a", "/b"]],
                "pages": {"/a": [90, 100, 120], "/b": [90, 100, 107]},
            }
        )
        self.assertEqual(small["status"], "inconclusive")
        self.assertEqual(small["reasons"], ["small_sample"])
        self.assertEqual(small["eligible_pairs"], 1)
        self.assertEqual(small["excluded_pairs"], 0)
        self.assertEqual(small["excluded_reasons"], {})
        self.assertIsNone(small["sensitivity"]["relative"]["eligible_trimmed_mean"])
        self.assertIsNone(small["sensitivity"]["relative"]["eligible_leave_one_out"])

    def test_overlap_handling(self):
        base = [([90, 100, 120], [90, 100, 107])] * 10
        for value, expected in [
            (..., "unknown"),
            (None, "unknown"),
            (0, "unknown"),
            ("false", "unknown"),
            (True, "overlapping"),
        ]:
            with self.subTest(overlap=value):
                report = gsc_ops.cohort(_make_study(base, overlap=value))
                self.assertEqual(report["overlap_status"], expected)
                self.assertEqual(report["status"], "inconclusive")
                self.assertEqual(report["reasons"], ["overlap_or_unknown"])
                self.assertFalse(report["sensitivity"]["screening_passed"])
                self.assertNotIn("clicks_per_pair", report)
                self.assertNotIn("bootstrap95", report)
                self.assertNotIn("metrics", report)

    def test_invalid_inputs_still_rejected(self):
        for bad_value in (-1, True, 1.5, 10**12 + 1):
            with self.subTest(value=bad_value):
                study = _make_study([([90, 100, bad_value], [90, 100, 107])] * 10)
                with self.assertRaises(ValueError):
                    gsc_ops.cohort(study)

        self_pair = {
            "commit": "deadbee",
            "days": 14,
            "overlap": False,
            "pairs": [["/a", "/a"]],
            "pages": {"/a": [90, 100, 120]},
        }
        with self.assertRaises(ValueError):
            gsc_ops.cohort(self_pair)


if __name__ == "__main__":
    unittest.main()
