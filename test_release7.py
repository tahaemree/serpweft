import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from gsc_release import prepare, verify
from test_v600 import clean_base


class Bundle(unittest.TestCase):
    def test_bundle(self):
        data = json.loads(
            (Path(__file__).parent / "examples/dashboard.json").read_text()
        )
        with TemporaryDirectory() as tmp:
            destination = Path(tmp) / "out"
            manifest = prepare(data, destination)
            self.assertTrue(manifest["blocking"])
            self.assertNotIn(
                "example.org", (destination / "review.md").read_text(encoding="utf8")
            )
            self.assertTrue(verify(destination)["verified"])
            with self.assertRaises(ValueError):
                prepare(data, destination)
            (destination / "report.html").write_text("changed")
            with self.assertRaises(ValueError):
                verify(destination)

    def test_real_build(self):
        source = clean_base()
        source.pop("review")
        source["page"] = "https://example.org/"
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for folder in ["before", "after"]:
                (root / folder).mkdir()
                (root / folder / "index.html").write_text(
                    "<title>Tea</title><h1>Tea</h1>"
                )
            deployment = root / "deployed.json"
            deployment.write_text(
                json.dumps(
                    {"/": {"status": 200, "html": "<title>Tea</title><h1>Tea</h1>"}}
                )
            )
            data = dict(
                workspace=source,
                build=dict(
                    base=source["page"],
                    before=str(root / "before"),
                    after=str(root / "after"),
                    options=dict(deployment=str(deployment)),
                ),
            )
            self.assertEqual(prepare(data, root / "out")["blocking"], 0)
            self.assertTrue(verify(root / "out")["verified"])
            data["build"]["base"] = "https://elsewhere.org/"
            with self.assertRaises(ValueError):
                prepare(data, root / "bad")

    def test_risk(self):
        from unittest.mock import patch, AsyncMock
        from test_gsc_server import _load_module
        import asyncio
        import os

        fixture = Path(__file__).parent / "examples/workspace.json"
        data = json.loads(fixture.read_text())
        module = _load_module({"GSC_ALLOWED_SITES": data["site_url"]})
        env = {
            "SERPWEFT_WORKSPACE": str(fixture),
            "SERPWEFT_CLIENT": data["client"],
            "SERPWEFT_COMMIT": data["commit"],
        }
        window = dict(
            start="2025-01-01", end="2025-01-28", totals={}, visible_click_share=1
        )
        mock = AsyncMock(
            return_value=dict(
                evidence_limits=["ai_share_shift"], current=window, previous=window
            )
        )
        with patch.dict(os.environ, env), patch.object(module, "plan_page_fix", mock):
            result = asyncio.run(
                module.preview_seo_change(
                    data["site_url"], data["page"], "title", include_ai=True
                )
            )
        self.assertEqual(result["risk"], "high")
        self.assertTrue(mock.call_args.kwargs["include_ai"])
        self.assertIn("ai_share_shift", result["checks"])
