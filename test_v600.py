import copy
import json
from pathlib import Path
import unittest

import gsc_workspace as ws

FIXTURE = Path(__file__).parent / "examples" / "workspace.json"
REV = "b" * 40
SITE = "sc-domain:example.org"
PAGE = "https://example.org/guides/coffee/"


def clean_base():
    return {
        "client": "acme-web",
        "site_url": SITE,
        "page": PAGE,
        "commit": REV,
        "review": {
            "commit": REV,
            "focus": {"url": PAGE, "file": "guides/coffee/index.html"},
            "blocking": 0,
            "regressions": [],
            "evidence": {"routes": 2, "status_observed": 2, "render_observed": 2},
            "impact": {"affected_pages": 1},
        },
    }


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.sample = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_sample_fixture_plan_and_siblings(self):
        out = ws.workspace(self.sample)
        self.assertEqual(out["schema"], "serpweft-workspace/1")
        self.assertFalse(out["auto_publish"])
        self.assertFalse(out["publish"]["ready_to_publish"])
        self.assertEqual(out["risk"], "high")
        self.assertEqual(out["execution"], "offline_plan_only")
        codes = {b["code"] for b in out["blockers"]}
        self.assertTrue(
            {"review_blocking_errors", "focus_page_error", "performance_regression", "prior_decline"}
            <= codes
        )
        self.assertEqual(
            [t["page"] for t in out["tasks"]],
            [
                PAGE,
                "https://example.org/guides/tea/",
                "https://example.org/",
            ],
        )
        self.assertEqual(
            [(t["file"], t["traffic_clicks"]) for t in out["tasks"][:2]],
            [
                ("guides/coffee/index.html", 120),
                ("guides/tea/index.html", 20),
            ],
        )
        self.assertEqual([t["page"] for t in out["sibling_tasks"]], ["https://example.org/guides/tea/"])
        self.assertEqual(out["rollback"]["prior_experiment_id"], "coffee-01")
        self.assertIn("src/guides/template.tsx", out["rollback"]["affected_sources"])
        self.assertIn("unverified_siblings", out["evidence_gaps"])

    def test_empty_optional_evidence(self):
        out = ws.workspace(clean_base())
        self.assertEqual(out["blockers"], [])
        self.assertEqual(out["risk"], "unknown")
        self.assertEqual(out["publish"]["effective"], "pending")
        self.assertFalse(out["publish"]["ready_to_publish"])
        self.assertEqual(
            set(out["evidence_gaps"]),
            {
                "missing_routes",
                "missing_traffic",
                "missing_business",
                "missing_performance",
                "missing_experiments",
            },
        )
        self.assertEqual(len(out["tasks"]), 1)
        self.assertEqual(out["tasks"][0]["role"], "focus")

    def test_mismatches_rejected(self):
        bad_cases = []
        c = copy.deepcopy(self.sample)
        c["commit"] = "a" * 40
        bad_cases.append(c)
        c = copy.deepcopy(self.sample)
        c["commit"] = "deadbeef"
        bad_cases.append(c)
        c = copy.deepcopy(self.sample)
        c["page"] = "/guides/coffee/"
        bad_cases.append(c)
        c = copy.deepcopy(self.sample)
        c["page"] = PAGE + "?utm=1"
        bad_cases.append(c)
        c = copy.deepcopy(self.sample)
        c["page"] = "https://other.org/guides/coffee/"
        bad_cases.append(c)
        c = copy.deepcopy(self.sample)
        c["site_url"] = SITE + ",sc-domain:other.org"
        bad_cases.append(c)
        c = copy.deepcopy(self.sample)
        c["routes"]["client"] = "other-client"
        bad_cases.append(c)
        c = copy.deepcopy(self.sample)
        c["routes"]["by_url"]["https://other.org/x"] = "src/x.tsx"
        bad_cases.append(c)
        c = copy.deepcopy(self.sample)
        c["routes"]["by_url"][PAGE] = "src/wrong.tsx"
        bad_cases.append(c)
        c = copy.deepcopy(self.sample)
        c["traffic"]["returned_clicks"] = 999
        bad_cases.append(c)
        c = copy.deepcopy(self.sample)
        c["business"]["origin"] = "https://other.org"
        bad_cases.append(c)
        c = copy.deepcopy(self.sample)
        c["experiments"]["records"][0]["site_url"] = "sc-domain:other.org"
        bad_cases.append(c)
        c = copy.deepcopy(self.sample)
        c["experiments"]["records"][0]["id"] = 123
        bad_cases.append(c)
        c = copy.deepcopy(self.sample)
        c["experiments"]["records"][0]["outcome"]["click_delta"] = "bad"
        bad_cases.append(c)
        c = copy.deepcopy(self.sample)
        c["review"]["site_url"] = "sc-domain:other.org"
        bad_cases.append(c)
        c = copy.deepcopy(self.sample)
        c["review"]["regressions"][0]["level"] = "warning"
        bad_cases.append(c)
        c = copy.deepcopy(self.sample)
        c["commands"] = ["echo nope"]
        bad_cases.append(c)
        c = copy.deepcopy(self.sample)
        c["publish"]["commit"] = "a" * 40
        bad_cases.append(c)
        for case in bad_cases:
            with self.assertRaises(ValueError):
                ws.workspace(case)

    def test_blockers_and_user_publish_decisions(self):
        blocked = copy.deepcopy(self.sample)
        blocked["publish"] = {"decision": "approve", "approved_by": "owner"}
        out = ws.workspace(blocked)
        self.assertEqual(out["publish"]["effective"], "blocked")
        self.assertFalse(out["publish"]["ready_to_publish"])

        incomplete = clean_base()
        incomplete["review"]["evidence"]["status_observed"] = 1
        incomplete["publish"] = {"decision": "approve", "approved_by": "owner"}
        out = ws.workspace(incomplete)
        self.assertIn("incomplete_deployment_evidence", {b["code"] for b in out["blockers"]})
        self.assertFalse(out["publish"]["ready_to_publish"])

        unattributed = clean_base()
        unattributed["publish"] = {"decision": "approve"}
        out = ws.workspace(unattributed)
        self.assertIn("publish_approval_unattributed", {b["code"] for b in out["blockers"]})
        self.assertFalse(out["publish"]["ready_to_publish"])

        approved = clean_base()
        approved["publish"] = {"decision": "approve", "approved_by": "owner", "note": "Verified"}
        out = ws.workspace(approved)
        self.assertEqual(out["publish"]["effective"], "approved_for_manual_publish")
        self.assertTrue(out["publish"]["ready_to_publish"])
        self.assertFalse(out["auto_publish"])

        for decision, expected in (("hold", "hold"), ("reject", "rejected")):
            case = clean_base()
            case["publish"] = {"decision": decision}
            res = ws.workspace(case)
            self.assertEqual(res["publish"]["effective"], expected)
            self.assertFalse(res["publish"]["ready_to_publish"])

    def test_bounded_plan_and_no_io_imports(self):
        data = copy.deepcopy(self.sample)
        data["max_pages"] = 2
        out = ws.workspace(data)
        self.assertEqual(len(out["tasks"]), 2)
        self.assertEqual(out["total_candidates"], 3)
        self.assertTrue(out["truncated"])
        src = Path(ws.__file__).read_text(encoding="utf-8")
        for forbidden in ("import os", "import subprocess", "import socket", "pathlib", "open("):
            self.assertNotIn(forbidden, src)


class IntegratedWorkspace(unittest.TestCase):
    def test_devices_and_revision(self):
        data = clean_base()
        data["performance"] = {
            "commit": REV,
            "entries": [{"url": PAGE, "status": status} for status in ("fail", "pass", "incomplete")],
        }
        result = ws.workspace(data)
        self.assertIn("performance_regression", result["publish"]["blockers"])
        self.assertIn("performance_incomplete", result["evidence_gaps"])
        data["performance"]["commit"] = "d" * 40
        with self.assertRaises(ValueError):
            ws.workspace(data)

    def test_host_binding(self):
        from test_gsc_server import _load_module
        from unittest.mock import patch
        import os

        data = json.loads(FIXTURE.read_text(encoding="utf8"))
        mod = _load_module()
        with patch.dict(
            os.environ,
            {
                "SERPWEFT_WORKSPACE": str(FIXTURE),
                "SERPWEFT_CLIENT": data["client"],
                "SERPWEFT_COMMIT": data["commit"],
            },
        ):
            args = (data["site_url"], data["page"])
            plan = mod._workspace_preview(*args, data["review"])
            self.assertFalse(plan["auto_publish"])
            self.assertLessEqual(len(plan["tasks"]), 10)
            with self.assertRaises(ValueError):
                mod._workspace_preview(*args, {})
            with (
                patch.dict(os.environ, {"SERPWEFT_CLIENT": "wrong-client"}),
                self.assertRaises(ValueError),
            ):
                mod._workspace_preview(*args, None)

    def test_config(self):
        import contextlib, io, sys, tomllib
        from unittest.mock import patch
        from test_gsc_server import _load_module

        mod = _load_module()
        for client in ("codex", "claude", "cursor"):
            output = io.StringIO()
            with (
                patch.object(
                    sys,
                    "argv",
                    ["serpweft", "setup", "--client", client, "--site", SITE, "--profile", "demo"],
                ),
                contextlib.redirect_stdout(output),
            ):
                mod.main()
            cfg = (
                tomllib.loads(output.getvalue())["mcp_servers"]
                if client == "codex"
                else json.loads(output.getvalue())["mcpServers"]
            )
            self.assertEqual(cfg["serpweft"]["env"], {"GSC_PROFILE": "demo", "GSC_ALLOWED_SITES": SITE})
