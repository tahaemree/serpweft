import unittest
from test_v600 import clean_base, PAGE
from gsc_workspace import workspace


class Gate(unittest.TestCase):
    def approved(self, **fields):
        return workspace(
            dict(
                clean_base(),
                publish=dict(decision="approve", approved_by="tester"),
                **fields,
            )
        )["publish"]["ready_to_publish"]

    def test_empty_routes(self):
        for n in (0, 1):
            review = clean_base()["review"]
            review.update(
                after_pages=2,
                evidence=dict(routes=n, status_observed=n, render_observed=n),
            )
            self.assertFalse(self.approved(review=review))

    def test_focus_metrics(self):
        for pages in (
            {PAGE: {}},
            {PAGE: {"status": "unknown"}},
            {"https://example.org/other": {"lcp_ms": 30}},
        ):
            self.assertFalse(
                self.approved(
                    required_evidence=["performance"], performance=dict(pages=pages)
                )
            )
        self.assertTrue(
            self.approved(
                required_evidence=["performance"],
                performance=dict(pages={PAGE: {"cls": 0}}),
            )
        )

    def test_zero_vs_absent(self):
        for key, expected in [
            ("other.html", False),
            ("guides/coffee/index.html", True),
        ]:
            self.assertEqual(
                self.approved(
                    required_evidence=["traffic"], traffic={"weights": {key: 0}}
                ),
                expected,
            )


class Window(unittest.TestCase):
    def test_comparison(self):
        import json
        from test_v600 import FIXTURE

        for key, val in (
            ("from", "2026-06-26"),
            ("through", "2026-06-27"),
            ("timezone", "UTC"),
            ("site_url", None),
        ):
            data = json.loads(FIXTURE.read_text())
            original = workspace(data)
            self.assertTrue(original["change_impact"]["events_comparable"])
            if val is None:
                del data["traffic"][key]
            else:
                data["traffic"][key] = val
            bad = workspace(data)
            self.assertFalse(bad["change_impact"]["events_comparable"])
            self.assertEqual(
                original["tasks"][0]["priority_score"]
                - bad["tasks"][0]["priority_score"],
                6,
            )


class Retry(unittest.TestCase):
    def test_independent(self):
        from unittest.mock import patch
        from datetime import datetime, timezone, timedelta
        from gsc_live import watch

        now = datetime.now(timezone.utc)
        data = dict(
            commit="a" * 40,
            published_at=now.isoformat(),
            budget=2,
            pages=[
                dict(
                    url="https://example.org/" + str(i), canonical=None, indexable=True
                )
                for i in range(2)
            ],
        )
        with (
            patch.dict("os.environ", SERPWEFT_WATCH_HOSTS="example.org"),
            patch(
                "gsc_live.observe",
                side_effect=[
                    [],
                    ["unobserved"],
                    [],
                    ["title"],
                    ["unobserved"],
                    ["unobserved"],
                    ["unobserved"],
                ],
            ),
        ):
            for m, n in [
                (15, 2),
                (16, 0),
                (20, 1),
                (1440, 2),
                (1445, 1),
                (1460, 1),
                (1461, 0),
            ]:
                report = data["previous"] = watch(data, now + timedelta(minutes=m))
                self.assertEqual(report["requests"], n)
                if m == 20:
                    self.assertEqual(report["resolved"], ["1:unobserved"])
            self.assertEqual(report["states"][1]["status"], "unreachable")
            self.assertEqual(report["completed"], [15])


class Budgets(unittest.TestCase):
    def test_race(self):
        from concurrent.futures import ThreadPoolExecutor
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from unittest.mock import patch
        from gsc_live import provider

        data = dict(
            provider="semrush",
            target="https://example.org/",
            estimated_cents=2,
            budget_cents=2,
        )

        def attempt(_):
            try:
                provider(dict(data, execute=True))
                return 1
            except ValueError:
                return 0

        with (
            TemporaryDirectory() as td,
            patch("gsc_live.request", return_value=(200, {}, "q;p;url")) as req,
            patch.dict(
                "os.environ",
                SERPWEFT_SEMRUSH_KEY="PRIVATE",
                SERPWEFT_LEDGER=str(Path(td) / "ledger.db"),
                SERPWEFT_DAILY_CENTS="5",
                SERPWEFT_MONTHLY_CENTS="3",
            ),
        ):
            for count in (1, 0):
                with (
                    patch.dict(
                        "os.environ", SERPWEFT_APPROVE=provider(data)["approval"]
                    ),
                    ThreadPoolExecutor(4) as pool,
                ):
                    self.assertEqual(sum(pool.map(attempt, range(4))), count)
            self.assertEqual(req.call_count, 1)


class Pilot(unittest.TestCase):
    def test_gate(self):
        from gsc_ops import pilot

        rows = [
            dict(
                project=str(i % 5),
                pr=str(i),
                seconds=1,
                followup="measured",
                labels=[dict(id=str(j), verdict="confirmed") for j in range(2)],
            )
            for i in range(100)
        ]
        small = pilot(dict(reviews=rows[:1]))
        self.assertFalse(small["precision_target_met"])
        self.assertLess(small["precision_ci95"][0], 0.5)
        self.assertEqual(pilot(dict(reviews=rows))["readiness"], "review_candidate")
        rows[0]["followup"] = "due"
        self.assertEqual(pilot(dict(reviews=rows))["readiness"], "hold")


class Simulation(unittest.TestCase):
    def test_scope(self):
        import json
        from pathlib import Path

        data = json.loads(
            Path(__file__)
            .with_name("examples")
            .joinpath("workspace.json")
            .read_text(encoding="utf8")
        )
        src = "src/guides/template.tsx"
        data.update(changed_files=[src, "unknown.jsx"], change_types={src: "canonical"})
        mapped, unknown = workspace(data)["simulation"]
        self.assertEqual(mapped["risk"], "high")
        self.assertIn(data["page"], mapped["sample"])
        self.assertEqual(unknown["risk"], "unknown")
        data["change_types"]["oops"] = "other"
        with self.assertRaises(ValueError):
            workspace(data)


class Timing(unittest.TestCase):
    def test_limits(self):
        from gsc_capture import capture_pages

        for delay in (-1, 5001, True):
            with self.assertRaises(ValueError):
                capture_pages("http://127.0.0.1:8000", ["/"], settle_ms=delay)


class Matching(unittest.TestCase):
    def test_matching(self):
        import json
        from pathlib import Path
        from gsc_study import match_controls

        data = json.loads((Path(__file__).parent / "examples/match.json").read_text())
        result = match_controls(data)
        self.assertEqual(len(result["pairs"]), 5)
        data["pages"].reverse()
        self.assertEqual(result, match_controls(data))
        data["pages"][0]["overlap"] = True
        data["pages"][1]["country"] = "US"
        self.assertEqual(match_controls(data)["status"], "insufficient_pairs")


class Observations(unittest.TestCase):
    def test_measures(self):
        from gsc_live import normalize_provider, ENDPOINTS

        for name, value in {
            "pagespeed": {"categories": {"performance": {"score": 0}}},
            "crux": {
                "record": {
                    "metrics": {
                        "cumulative_layout_shift": {"percentiles": {"p75": "0.04"}}
                    }
                }
            },
            "semrush": [dict(keyword="x", position=1, url="https://example.org/")],
            "ahrefs": {"domain_rating": {"domain_rating": 45}},
            "seranking": {"backlinks": 12},
            "dataforseo": {
                "cost": 0.01,
                "tasks": [
                    {"result": [{"items": [{"metrics": {"organic": {"count": 5}}}]}]}
                ],
            },
        }.items():
            with self.subTest(name=name):
                data = dict(
                    provider=name,
                    endpoint=ENDPOINTS[name],
                    target="https://example.org/",
                    fetched_at="2026-10-12T12:00Z",
                    result=value,
                )
                self.assertEqual(len(normalize_provider(data)["metrics"]), 1)
                data["result"] = [] if name == "semrush" else {}
                self.assertEqual(normalize_provider(data)["status"], "unmapped")


class Dashboard(unittest.TestCase):
    def test_revision(self):
        from pathlib import Path
        import json
        from gsc_dashboard import dashboard

        data = json.loads(
            (Path(__file__).parent / "examples/dashboard.json").read_text()
        )
        data["operations"]["rows"][0]["service"] = "<img src=x>"
        self.assertIn("&lt;img src=x&gt;", dashboard(data))
        data["operations"]["commit"] = "a" * 40
        with self.assertRaises(ValueError):
            dashboard(data)


class Regenerate(unittest.TestCase):
    def test_changed_digest(self):
        import hashlib, json, tempfile
        from pathlib import Path
        from gsc_release import prepare, verify

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            manifest = prepare(dict(workspace=clean_base()), out)
            for name in ["agent.json", "report.html", "review.md", "panels.json"]:
                with self.subTest(name=name):
                    raw = (out / name).read_bytes()
                    altered = b'{"build":{}}'
                    (out / name).write_bytes(altered)
                    manifest["files"][name] = hashlib.sha256(altered).hexdigest()
                    (out / "manifest.json").write_text(json.dumps(manifest))
                    with self.assertRaises(ValueError):
                        verify(out)
                    (out / name).write_bytes(raw)
                    manifest["files"][name] = hashlib.sha256(raw).hexdigest()
