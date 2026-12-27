"""First login, new properties and low-traffic sites."""

import json
import tempfile
import unittest
from zoneinfo import ZoneInfo
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from google.auth.exceptions import RefreshError, TransportError
from google_auth_oauthlib.flow import WSGITimeoutError
from oauthlib.oauth2.rfc6749.errors import AccessDeniedError

import gsc_auth as auth
import gsc_opportunities as opps
import gsc_verify as verify
from test_agent import FRESH, PAGE, SITE
from test_gsc_server import _load_module, _routed_service, _text


def query_row(query, page, impressions, position, clicks=0):
    return {
        "keys": [query, page],
        "clicks": clicks,
        "impressions": impressions,
        "position": position,
    }


class Login(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.client = {
            "client_id": "123-test.apps.googleusercontent.com",
            "client_secret": "dummy",
            "auth_uri": auth.AUTH_URI,
            "token_uri": auth.TOKEN_URI,
        }

    def error(self, path):
        with self.assertRaises(auth.AuthError) as caught:
            auth.login("seo", str(path))
        return str(caught.exception)

    def test_each_file_problem_has_its_own_message(self):
        missing = self.folder / "client.json"
        self.assertIn("absolute", self.error("client.json"))
        self.assertIn("not found", self.error(missing))
        self.assertIn("folder", self.error(self.folder))
        # Windows hides the real extension of a file saved as client.json.json.
        (self.folder / "client.json.json").write_text("{}")
        self.assertIn("client.json.json", self.error(missing))
        missing.write_text("not json")
        self.assertIn("not valid JSON", self.error(missing))
        missing.write_text(json.dumps({"web": self.client}))
        self.assertIn("Web application", self.error(missing))
        missing.write_text(json.dumps({"type": "service_account"}))
        self.assertIn("GSC_CREDENTIALS_PATH", self.error(missing))
        missing.write_text(json.dumps({"installed": {"auth_uri": auth.AUTH_URI}}))
        self.assertIn("Desktop app", self.error(missing))
        incomplete = {k: v for k, v in self.client.items() if k != "client_secret"}
        missing.write_text(json.dumps({"installed": incomplete}))
        self.assertIn("client_secret", self.error(missing))

    def test_byte_order_mark_is_accepted(self):
        path = self.folder / "client.json"
        path.write_text('{"installed": {}}', encoding="utf-8-sig")
        self.assertEqual(auth._read(str(path)), {"installed": {}})

    @patch.object(auth, "_vault")
    @patch.object(auth.InstalledAppFlow, "from_client_config")
    def test_browser_outcomes(self, create, vault):
        path = self.folder / "client.json"
        path.write_text(json.dumps({"installed": self.client}))
        for problem, expected in [
            (WSGITimeoutError("secret-url"), "three minutes"),
            (AccessDeniedError("secret-url"), "declined"),
        ]:
            create.return_value.run_local_server.side_effect = problem
            message = self.error(path)
            self.assertIn(expected, message)
            self.assertNotIn("secret-url", message)
        vault().set_password.assert_not_called()


class Doctor(unittest.IsolatedAsyncioTestCase):
    async def test_offline_check_sees_a_missing_login(self):
        mod = _load_module({"GSC_PROFILE": "seo"})
        with patch.object(mod.gsc_auth, "_vault") as vault:
            vault().get_password.return_value = None
            report = await mod.doctor()
            self.assertIn("login --profile seo", " ".join(report["issues"]))
            vault().get_password.return_value = "private-grant"
            report = await mod.doctor()
            self.assertEqual(report["issues"], [])
            self.assertNotIn("private-grant", json.dumps(report))
            vault().get_password.side_effect = OSError("private-detail")
            report = await mod.doctor()
        self.assertIn("credential store", " ".join(report["issues"]))
        self.assertNotIn("private-detail", json.dumps(report))

    async def test_expired_login_says_what_to_do(self):
        for env, expected in [
            ({"GSC_PROFILE": "seo"}, "login --profile seo"),
            ({"GSC_CREDENTIALS_PATH": "/key.json"}, "service account"),
        ]:
            mod = _load_module(env)
            problem = RefreshError("invalid_grant: private-detail", {})
            with patch.object(mod, "get_gsc_service", side_effect=problem):
                message = _text(await mod.list_properties())
            self.assertIn(expected, message)
            self.assertNotIn("private-detail", message)

    async def test_network_failure_is_not_an_expired_login(self):
        mod = _load_module({"GSC_PROFILE": "seo"})
        for problem in (
            TransportError("private-detail"),
            RefreshError("private-detail", retryable=True),
        ):
            with patch.object(mod, "get_gsc_service", side_effect=problem):
                message = _text(await mod.list_properties())
            self.assertIn("reach Google", message)
            self.assertNotIn("private-detail", message)


class SmallSites(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def route(previous):
        """A property with six queries on page two, and data since June only."""

        def respond(body):
            if body["endDate"] < "2026-06-01" and not previous:
                return {}
            if not body.get("dimensions"):
                return {"rows": [{"clicks": 0, "impressions": 540, "position": 12}]}
            rows = [query_row(f"q{i}", f"{PAGE}{i}", 90, 12) for i in range(6)]
            if body["dimensions"] == ["page"]:
                rows = [{**r, "keys": r["keys"][1:]} for r in rows]
            return {"rows": rows}

        return respond

    async def report(self, previous):
        mod = _load_module()
        api = _routed_service(self.route(previous), FRESH)
        with patch.object(mod, "get_gsc_service", return_value=api):
            return await mod.seo_health_report(SITE)

    async def test_new_property_is_reported_without_a_comparison(self):
        report = await self.report(previous=False)
        self.assertEqual(report["status"], "no_baseline")
        self.assertIsNone(report["previous"]["metrics"])
        self.assertIsNone(report["click_delta"])
        self.assertIsNone(report["click_change_pct"])
        self.assertEqual(len(report["tasks"]), 5)
        self.assertEqual(report["tasks"][0]["next_call"]["tool"], "plan_page_fix")
        # The absent period explains its own empty windows.
        self.assertNotIn("empty", [w["reason"] for w in report["data_limits"]])

    async def test_low_traffic_property_gets_low_confidence_tasks(self):
        report = await self.report(previous=True)
        signal = report["tasks"][0]["signals"][0]
        self.assertEqual(signal["kind"], "near_first_page")
        self.assertEqual(signal["evidence"]["confidence"], "low")
        self.assertEqual(report["click_delta"], 0)

    async def test_quick_wins_lists_them_apart(self):
        mod = _load_module()
        api = _routed_service(self.route(True), FRESH)
        with patch.object(mod, "get_gsc_service", return_value=api):
            result = await mod.find_quick_wins(SITE, limit=4)
        self.assertEqual(result["candidates"], [])
        self.assertEqual(len(result["near_first_page"]), 4)

    def test_near_first_page_bounds(self):
        rows = [
            query_row("first page", "a", 500, 10),
            query_row("too rare", "a", 9, 12),
            query_row("too deep", "a", 500, 20.1),
            query_row("rare", "a", 10, 10.1),
            query_row("common", "b", 400, 20),
            {"keys": ["no position", "a"], "clicks": 0, "impressions": 500},
        ]
        found = opps.near_first_page(rows, 10)
        self.assertEqual([r["query"] for r in found], ["common", "rare"])
        self.assertEqual([r["confidence"] for r in found], ["medium", "low"])
        self.assertEqual(len(opps.near_first_page(rows, 1)), 1)

    def test_observed_losses_stay_first(self):
        rows = [query_row("q", "big", 9000, 12)]
        page = {"keys": ["lost"], "clicks": 5, "impressions": 50}
        tasks = opps.backlog(
            [[], [page], [{**page, "clicks": 1}]], [[], rows], 5, False
        )
        self.assertEqual([t["page"] for t in tasks], ["lost", "big"])

    async def test_quiet_fortnight_uses_an_older_settled_day(self):
        day = datetime.now(ZoneInfo("America/Los_Angeles")).date() - timedelta(days=30)
        recent = (datetime.now(ZoneInfo("America/Los_Angeles")).date() - timedelta(days=10)).isoformat()
        calls = []

        def freshness(body):
            calls.append(body["dataState"])
            if body["startDate"] == recent:
                return {}
            return {"rows": [{"keys": ["2020-01-01"]}, {"keys": [day.isoformat()]}]}

        mod = _load_module()
        api = _routed_service(lambda body: {}, freshness)
        self.assertEqual(await mod._settled_through(api, SITE), day.isoformat())
        # Cached like every other freshness answer.
        await mod._settled_through(api, SITE)
        self.assertEqual(calls, ["all", "final", "final"])

    async def test_no_older_day_stays_unknown(self):
        mod = _load_module()
        self.assertIsNone(
            await mod._settled_through(_routed_service(lambda body: {}), SITE)
        )


class Duplicates(unittest.TestCase):
    PAGE = (
        "<title>{0}</title><meta name=description content='{1}'><h1>{2}</h1>"
        "<link rel=canonical href='{3}'>"
    )

    def scan(self, *pages):
        with tempfile.TemporaryDirectory() as tmp:
            for i, page in enumerate(pages):
                url = f"https://example.com/{i}.html"
                Path(tmp, f"{i}.html").write_text(
                    self.PAGE.format(*page, url), encoding="utf-8"
                )
            return verify.scan(Path(tmp), "https://example.com/")

    def test_shared_heading_and_description(self):
        before = self.scan(("A", "one", "First"), ("B", "two", "Second"))
        after = self.scan(("A", "same", "Shared"), ("B", "SAME", "shared "))
        self.assertEqual(
            {r["code"] for r in verify.compare(before, after)["regressions"]},
            {"duplicate_h1", "duplicate_description"},
        )
        self.assertEqual(verify.compare(before, before)["duplicates"], [])

    def test_existing_duplicates_are_listed_but_do_not_fail(self):
        pages = self.scan(("A", "one", "Shared"), ("B", "two", "Shared"))
        result = verify.compare(pages, pages)
        self.assertEqual(result["regressions"], [])
        self.assertEqual(
            result["duplicates"],
            [{"code": "duplicate_h1", "files": ["0.html", "1.html"], "count": 2}],
        )

    def test_renaming_one_page_does_not_touch_its_duplicate(self):
        page = {"_meta": {"shared": {"h1": "a.html"}}, "duplicate_h1": 1}
        other = {"_meta": {"shared": {"h1": "b.html"}}, "duplicate_h1": 1}
        result = verify.impact(
            {"a.html": page, "b.html": page}, {"b.html": other, "c.html": other}
        )
        self.assertEqual(result["sample"], ["a.html", "c.html"])
        self.assertEqual(result["metadata_changes"], {})

    def test_long_descriptions_are_compared_in_full(self):
        base = "x" * 300
        pages = self.scan(("A", base + "1", "One"), ("B", base + "2", "Two"))
        self.assertEqual(verify.compare(pages, pages)["duplicates"], [])


class ToolText(unittest.IsolatedAsyncioTestCase):
    async def test_definitions_stay_compact(self):
        mod = _load_module()
        tools = await mod.mcp.list_tools()
        size = sum(len(json.dumps(t.model_dump(exclude_none=True))) for t in tools)
        self.assertLess(size, 20_000)
        self.assertIn("subdomains", mod.mcp.instructions)

    async def test_source_indentation_is_not_sent(self):
        # Python 3.13 strips it while compiling. Older versions keep it.
        mod = _load_module()

        async def sample_tool() -> str:
            return ""

        sample_tool.__doc__ = "First.\n\n    Args:\n        name: Text.\n    "
        mod.structured_tool(sample_tool)
        tools = {t.name: t.description for t in await mod.mcp.list_tools()}
        self.assertEqual(tools["sample_tool"], "First.\n\nArgs:\n    name: Text.")
