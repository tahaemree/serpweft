"""Offline unit tests for gsc_study.py (SerpWeft stage 540)."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import gsc_ops
import gsc_study


def _make_pairs(n=10, base="https://example.org"):
    return [[f"{base}/t/{i}", f"{base}/c/{i}"] for i in range(1, n + 1)]


def _make_study_input(**overrides):
    data = {
        "id": "product-title-01",
        "site_url": "sc-domain:example.org",
        "locale": "en-US",
        "device": "mobile",
        "template": "product",
        "search_type": "web",
        "commit": "deadbee",
        "primary_metric": "relative",
        "registered_on": "2026-01-01",
        "deployed_on": "2026-01-02",
        "horizon_days": 14,
        "note": "Product title pattern test",
        "power_plan": {"alpha": 0.05, "power": 0.80, "target_mde": 0.10},
        "pairs": _make_pairs(10),
    }
    data.update(overrides)
    return data


def _make_pages(pairs, treat_post=None, ctrl_post=105, pre1=100, pre2=100):
    defaults = [128, 132, 130, 129, 131, 130, 127, 133, 130, 130]
    pages = {}
    for idx, (t_url, c_url) in enumerate(pairs):
        if treat_post is None:
            tc = defaults[idx] if idx < len(defaults) else 130
        elif isinstance(treat_post, list):
            tc = treat_post[idx]
        else:
            tc = treat_post
        if isinstance(ctrl_post, list):
            cc = ctrl_post[idx]
        else:
            cc = ctrl_post
        pages[t_url] = [pre1, pre2, tc]
        pages[c_url] = [pre1, pre2, cc]
    return pages


def _make_eval_data(study, pages=None, **overrides):
    data = {
        "site_url": study["site_url"],
        "locale": study["locale"],
        "device": study["device"],
        "template": study["template"],
        "search_type": study["search_type"],
        "commit": study["commit"],
        "days": study["horizon_days"],
        "overlap": False,
        "data_state": "final",
        "as_of": "2026-01-20",
        "windows": {
            "pre1": ["2025-12-05", "2025-12-18"],
            "pre2": ["2025-12-19", "2026-01-01"],
            "post": ["2026-01-03", "2026-01-16"],
        },
        "pages": _make_pages(study["pairs"]) if pages is None else pages,
    }
    data.update(overrides)
    return data


def _run_cli(argv):
    out = io.StringIO()
    err = io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = gsc_study.main(argv)
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
    return code, out.getvalue(), err.getvalue()


class StudyRegistrationAndPersistence(unittest.TestCase):
    def test_build_and_verify_digest(self):
        study = gsc_study.build_study(_make_study_input())
        self.assertEqual(len(study["digest"]), 64)
        self.assertEqual(gsc_study.verify_study(study, expected_id="product-title-01"), study)

        tampered = dict(study, primary_metric="absolute")
        with self.assertRaises(ValueError):
            gsc_study.verify_study(tampered)

        tampered_pairs = json.loads(json.dumps(study))
        tampered_pairs["pairs"][0][1] = "https://example.org/c/999"
        with self.assertRaises(ValueError):
            gsc_study.verify_study(tampered_pairs)

    def test_predeployment_and_scope_validation(self):
        with self.assertRaises(ValueError):
            gsc_study.build_study(_make_study_input(registered_on="2026-01-03"))
        with self.assertRaises(ValueError):
            gsc_study.build_study(_make_study_input(horizon_days=30))
        with self.assertRaises(ValueError):
            gsc_study.build_study(_make_study_input(primary_metric="ctr"))
        with self.assertRaises(ValueError):
            gsc_study.build_study(_make_study_input(device="smartwatch"))
        with self.assertRaises(ValueError):
            gsc_study.build_study(_make_study_input(commit="NOTHEX!"))

        dup_pairs = _make_pairs(10)
        dup_pairs[1][1] = dup_pairs[0][0]
        with self.assertRaises(ValueError):
            gsc_study.build_study(_make_study_input(pairs=dup_pairs))

        encoded_dup = _make_pairs(10)
        encoded_dup[1][0] = "https://example.org/%74/1"
        with self.assertRaises(ValueError):
            gsc_study.build_study(_make_study_input(pairs=encoded_dup))

        out_of_prop = _make_pairs(10)
        out_of_prop[0][1] = "https://other.org/c/1"
        with self.assertRaises(ValueError):
            gsc_study.build_study(_make_study_input(pairs=out_of_prop))

    def test_exclusive_save_duplicates_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            study = gsc_study.build_study(_make_study_input())
            saved_path = gsc_study.save_study(study, tmp)
            self.assertTrue(saved_path.is_file())
            self.assertEqual(gsc_study.load_study(study["id"], tmp)["digest"], study["digest"])

            # Same ID rejected.
            with self.assertRaises(ValueError):
                gsc_study.save_study(study, tmp)

            # Different ID, identical scope/commit/horizon/pairs rejected.
            dup = gsc_study.build_study(_make_study_input(id="product-title-02"))
            with self.assertRaises(ValueError):
                gsc_study.save_study(dup, tmp)

            # Post-outcome edit on disk fails digest check.
            raw = json.loads(saved_path.read_text(encoding="utf-8"))
            raw["commit"] = "abcdef1"
            saved_path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaises(ValueError):
                gsc_study.load_study(study["id"], tmp)

            # Direct overwrite of existing ID still rejected by O_EXCL even if corrupted.
            with self.assertRaises(FileExistsError):
                gsc_study.save_study(study, tmp)

    def test_store_dir_must_be_absolute_existing(self):
        with self.assertRaises(ValueError):
            gsc_study.resolve_store_dir("relative/path")
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                gsc_study.resolve_store_dir(None)


class StudyEvaluation(unittest.TestCase):
    def test_documented_relative_example_passes(self):
        study = gsc_study.build_study(_make_study_input())
        data = _make_eval_data(study)
        report = gsc_study.evaluate_study(study, data)

        self.assertEqual(report["status"], "positive")
        self.assertEqual(report["reasons"], [])
        self.assertEqual(report["primary_metric"], "relative")
        self.assertAlmostEqual(report["effect_per_pair"], 0.25, places=6)
        self.assertGreater(report["bootstrap95"][0], 0.0)
        self.assertAlmostEqual(report["cohort"]["clicks_per_pair"], 25.0, places=6)
        self.assertEqual(report["placebo"]["status"], "pass")
        self.assertTrue(report["sensitivity"]["cross_metric_aligned"])
        self.assertFalse(report["sensitivity"]["unstable"])
        self.assertFalse(report["causal_claim"])
        self.assertEqual(report["evidence_level"], "observational_only")

    def test_absolute_metric_matches_gsc_ops_cohort(self):
        study = gsc_study.build_study(_make_study_input(primary_metric="absolute"))
        data = _make_eval_data(study)
        expected = gsc_ops.cohort(
            {
                "commit": study["commit"],
                "days": study["horizon_days"],
                "primary_metric": "absolute",
                "overlap": False,
                "pairs": study["pairs"],
                "pages": data["pages"],
            }
        )
        report = gsc_study.evaluate_study(study, data)
        self.assertEqual(report["cohort"], expected)
        self.assertEqual(report["effect_per_pair"], expected["clicks_per_pair"])
        self.assertEqual(report["bootstrap95"], expected["bootstrap95"])
        self.assertEqual(report["status"], expected["status"])
        self.assertFalse(report["causal_claim"])

    def test_refuses_mismatched_property_scope_horizon_overlap_and_missing(self):
        study = gsc_study.build_study(_make_study_input())
        bad_cases = [
            {"site_url": "sc-domain:other.org"},
            {"locale": "tr-TR"},
            {"device": "desktop"},
            {"template": "article"},
            {"search_type": "image"},
            {"commit": "1234567"},
            {"days": 7},
            {"overlap": True},
            {"overlap": None},
            {"data_state": "all"},
            {"as_of": "2026-01-10"},
            {"study_digest": "0" * 64},
            {"study_id": "wrong-id"},
            {"windows": {"post": ["2026-01-02", "2026-01-15"]}},
            {"pairs": list(reversed(study["pairs"]))},
        ]
        for patch_fields in bad_cases:
            with self.subTest(patch_fields=patch_fields):
                with self.assertRaises(ValueError):
                    gsc_study.evaluate_study(study, _make_eval_data(study, **patch_fields))

        for missing_key in ("site_url", "locale", "device", "template", "commit", "days", "overlap", "pages"):
            with self.subTest(missing_key=missing_key):
                bad = _make_eval_data(study)
                del bad[missing_key]
                with self.assertRaises(ValueError):
                    gsc_study.evaluate_study(study, bad)

        # Non-web study requires explicit search_type.
        img_study = gsc_study.build_study(_make_study_input(id="img-01", search_type="image"))
        bad_img = _make_eval_data(img_study)
        del bad_img["search_type"]
        with self.assertRaises(ValueError):
            gsc_study.evaluate_study(img_study, bad_img)

    def test_placebo_preperiod_failure_forces_inconclusive(self):
        study = gsc_study.build_study(_make_study_input(primary_metric="absolute"))
        pages = {}
        for t_url, c_url in study["pairs"]:
            pages[t_url] = [100, 108, 138]
            pages[c_url] = [100, 100, 100]
        report = gsc_study.evaluate_study(study, _make_eval_data(study, pages=pages))
        self.assertEqual(report["placebo"]["status"], "failed")
        self.assertIn("placebo_failed", report["reasons"])
        self.assertEqual(report["status"], "inconclusive")

        # Extra historical placebo period also catches pre-deployment drift.
        clean_pages = _make_pages(study["pairs"])
        extra = [
            {
                "label": "pre_minus_1",
                "pages": {
                    u: ([100, 115, 115] if "/t/" in u else [100, 100, 100])
                    for pair in study["pairs"]
                    for u in pair
                },
            }
        ]
        report_extra = gsc_study.evaluate_study(
            study, _make_eval_data(study, pages=clean_pages, placebo_periods=extra)
        )
        self.assertEqual(report_extra["placebo"]["status"], "failed")
        self.assertEqual(report_extra["status"], "inconclusive")

    def test_missing_window_in_pages_stays_inconclusive(self):
        study = gsc_study.build_study(_make_study_input())
        pages = _make_pages(study["pairs"])
        pages[study["pairs"][0][0]][2] = None
        report = gsc_study.evaluate_study(study, _make_eval_data(study, pages=pages))
        self.assertEqual(report["status"], "inconclusive")
        self.assertIn("missing_window", report["reasons"])
        self.assertIsNone(report["effect_per_pair"])

    def test_confounded_controls_exclusion_and_validation(self):
        pairs = _make_pairs(12)
        study = gsc_study.build_study(_make_study_input(pairs=pairs, primary_metric="absolute"))
        pages = _make_pages(pairs, treat_post=130, ctrl_post=105)
        bad_ctrl = pairs[0][1]

        # Reject unknown or treatment URLs in confounded_controls.
        with self.assertRaises(ValueError):
            gsc_study.evaluate_study(
                study, _make_eval_data(study, pages=pages, confounded_controls=[pairs[0][0]])
            )
        with self.assertRaises(ValueError):
            gsc_study.evaluate_study(
                study, _make_eval_data(study, pages=pages, confounded_controls=["https://example.org/c/99"])
            )

        # Stable exclusion keeps status positive and reports comparison.
        report = gsc_study.evaluate_study(
            study,
            _make_eval_data(
                study,
                pages=pages,
                confounded_controls=[bad_ctrl],
                confounded_note="Control page had unrelated promo banner",
            ),
        )
        self.assertEqual(report["status"], "positive")
        self.assertIn("confounded_controls_excluded", report["warnings"])
        self.assertEqual(report["excluded_pairs"], [pairs[0]])
        self.assertEqual(report["cohort"]["pairs"], 11)
        self.assertFalse(report["sensitivity"]["confounded_comparison"]["changes_status"])

        # Exclusion that flips status marks sensitivity_unstable -> inconclusive.
        pages_flip = _make_pages(pairs, treat_post=130, ctrl_post=105)
        pages_flip[bad_ctrl] = [100, 100, 400]
        report_flip = gsc_study.evaluate_study(
            study, _make_eval_data(study, pages=pages_flip, confounded_controls=[bad_ctrl])
        )
        self.assertTrue(report_flip["sensitivity"]["confounded_comparison"]["changes_status"])
        self.assertIn("sensitivity_unstable", report_flip["reasons"])
        self.assertEqual(report_flip["status"], "inconclusive")

    def test_sensitivity_detects_leave_one_out_sign_flip(self):
        pairs = _make_pairs(10)
        study = gsc_study.build_study(_make_study_input(pairs=pairs, primary_metric="absolute"))
        treat_post = [250] + [100] * 9
        ctrl_post = [100] + [105] * 9
        pages = _make_pages(pairs, treat_post=treat_post, ctrl_post=ctrl_post)
        report = gsc_study.evaluate_study(study, _make_eval_data(study, pages=pages))
        self.assertTrue(report["sensitivity"]["leave_one_out"]["sign_flips"])
        self.assertTrue(report["sensitivity"]["unstable"])
        self.assertIn("sensitivity_unstable", report["reasons"])
        self.assertEqual(report["status"], "inconclusive")

    def test_rollback_during_window_and_post_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            orig = gsc_study.build_study(_make_study_input())
            gsc_study.save_study(orig, tmp)

            rb_during = gsc_study.build_study(
                _make_study_input(
                    id="product-title-01-rb",
                    commit="cafebabe",
                    registered_on="2026-01-08",
                    deployed_on="2026-01-08",
                    rollback_of=orig["id"],
                )
            )
            gsc_study.save_study(rb_during, tmp)

            found = gsc_study.find_rollbacks(orig["id"], tmp)
            self.assertEqual([r["id"] for r in found], ["product-title-01-rb"])
            report = gsc_study.evaluate_study(orig, _make_eval_data(orig), rollback_events=found)
            self.assertTrue(report["rollback"]["during_window"])
            self.assertIn("rolled_back", report["reasons"])
            self.assertEqual(report["status"], "inconclusive")

            # Post-window rollback warns without invalidating the settled post window.
            report_after = gsc_study.evaluate_study(
                orig, _make_eval_data(orig, rollback_on="2026-01-25")
            )
            self.assertTrue(report_after["rollback"]["post_window_rollback"])
            self.assertIn("post_window_rollback", report_after["warnings"])
            self.assertEqual(report_after["status"], "positive")

    def test_rollback_scope_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            orig = gsc_study.build_study(_make_study_input())
            gsc_study.save_study(orig, tmp)
            bad_rb = gsc_study.build_study(
                _make_study_input(
                    id="bad-rb",
                    device="desktop",
                    commit="cafebabe",
                    registered_on="2026-01-08",
                    deployed_on="2026-01-08",
                    rollback_of=orig["id"],
                )
            )
            with self.assertRaises(ValueError):
                gsc_study.save_study(bad_rb, tmp)

    def test_power_guidance(self):
        plan = gsc_study.power_guidance(
            metric="relative", sd=0.12, mde=0.10, alpha=0.05, power=0.80, baseline_clicks=100
        )
        self.assertGreater(plan["required_pairs"], 10)
        self.assertIsNone(plan["mde"])

        mde_check = gsc_study.power_guidance(
            metric="absolute", pairs=16, sd=10.0, baseline_clicks=100
        )
        self.assertAlmostEqual(mde_check["mde"], 7.00396, places=3)
        self.assertAlmostEqual(mde_check["mde_relative_to_baseline"], mde_check["mde"] / 100.0)
        self.assertFalse(mde_check["underpowered"])

        small = gsc_study.power_guidance(metric="absolute", pairs=5, sd=10.0)
        self.assertTrue(small["underpowered"])

        with self.assertRaises(ValueError):
            gsc_study.power_guidance(alpha=0.0, sd=1.0, mde=1.0)


class StudyCLI(unittest.TestCase):
    def test_cli_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            study_file = tmp_path / "study.json"
            eval_file = tmp_path / "eval.json"
            power_file = tmp_path / "power.json"
            rb_file = tmp_path / "rollback.json"

            raw_study = _make_study_input()
            study_file.write_text(json.dumps(raw_study), encoding="utf-8")
            power_file.write_text(
                json.dumps({"metric": "relative", "sd": 0.12, "mde": 0.10, "baseline_clicks": 100}),
                encoding="utf-8",
            )

            code, out, err = _run_cli(["power", str(power_file)])
            self.assertEqual(code, 0, err)
            self.assertGreater(json.loads(out)["required_pairs"], 10)

            code, out, err = _run_cli(
                ["register", str(study_file), "--dir", tmp, "--registered-on", "2026-01-01"]
            )
            self.assertEqual(code, 0, err)
            reg = json.loads(out)
            self.assertEqual(reg["id"], "product-title-01")

            # Duplicate register fails cleanly with exit code 2.
            code, _, _ = _run_cli(
                ["register", str(study_file), "--dir", tmp, "--registered-on", "2026-01-01"]
            )
            self.assertEqual(code, 2)

            code, out, err = _run_cli(["show", "product-title-01", "--dir", tmp])
            self.assertEqual(code, 0, err)
            loaded = json.loads(out)
            self.assertEqual(loaded["digest"], reg["digest"])

            code, out, err = _run_cli(["list", "--dir", tmp, "--site", "sc-domain:example.org"])
            self.assertEqual(code, 0, err)
            self.assertEqual(json.loads(out)["count"], 1)

            eval_file.write_text(json.dumps(_make_eval_data(loaded)), encoding="utf-8")
            code, out, err = _run_cli(
                ["evaluate", "product-title-01", str(eval_file), "--dir", tmp, "--save"]
            )
            self.assertEqual(code, 0, err)
            report = json.loads(out)
            self.assertEqual(report["status"], "positive")
            self.assertFalse(report["causal_claim"])
            self.assertTrue(Path(report["saved_to"]).is_file())

            # Re-saving same evaluation horizon is refused by exclusive create.
            code, _, _ = _run_cli(
                ["evaluate", "product-title-01", str(eval_file), "--dir", tmp, "--save"]
            )
            self.assertEqual(code, 2)

            # Register rollback via CLI and confirm evaluation detects it.
            rb_input = _make_study_input(
                id="product-title-01-rb",
                commit="cafebabe",
                registered_on="2026-01-08",
                deployed_on="2026-01-08",
            )
            rb_file.write_text(json.dumps(rb_input), encoding="utf-8")
            code, out, err = _run_cli(
                ["rollback", "product-title-01", str(rb_file), "--dir", tmp, "--registered-on", "2026-01-08"]
            )
            self.assertEqual(code, 0, err)
            self.assertEqual(json.loads(out)["rollback_of"], "product-title-01")

            code, out, err = _run_cli(["evaluate", "product-title-01", str(eval_file), "--dir", tmp])
            self.assertEqual(code, 0, err)
            after_rb = json.loads(out)
            self.assertEqual(after_rb["status"], "inconclusive")
            self.assertIn("rolled_back", after_rb["reasons"])


if __name__ == "__main__":
    unittest.main()
