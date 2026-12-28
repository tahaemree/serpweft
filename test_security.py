import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import gsc_auth as auth
from test_gsc_server import _load_module, _routed_service, _text


class TestAccess(unittest.IsolatedAsyncioTestCase):
    async def test_every_property_tool_denies_before_auth(self):
        m = _load_module({"GSC_ALLOW_WRITE": "true", "GSC_ALLOW_DESTRUCTIVE": "true"})
        with patch.object(m, "get_gsc_service") as api:
            for tool in await m.mcp.list_tools():
                self.assertTrue(tool.annotations.read_only_hint)
                self.assertFalse(tool.annotations.destructive_hint)
                if tool.name in ("get_capabilities", "list_properties", "doctor"):
                    continue
                self.assertIn("site_url", tool.input_schema["required"])
                args = {k: "test" for k in tool.input_schema["required"]}
                args["site_url"] = "https://example.com/another/"
                result = await m.mcp.call_tool(tool.name, args)
                self.assertTrue(result.is_error, tool.name)
                self.assertIn("not permitted", _text(result))
            api.assert_not_called()
        names = {t.name for t in await m.mcp.list_tools()}
        self.assertFalse(
            names.intersection(
                {
                    "submit_sitemap",
                    "delete_sitemap",
                    "delete_site",
                    "add_site",
                    "manage_sitemaps",
                    "reauthenticate",
                }
            )
        )

    async def test_empty_list_and_wildcard(self):
        for value in ["", "*"]:
            m = _load_module({"GSC_ALLOWED_SITES": value})
            with patch.object(m, "get_gsc_service") as api:
                self.assertTrue(
                    (await m.get_site_details("sc-domain:example.com")).is_error
                )
                if not value:
                    self.assertTrue((await m.list_properties()).is_error)
                api.assert_not_called()

    async def test_filtered_properties_and_masked_errors(self):
        m = _load_module({"GSC_ALLOWED_SITES": "sc-domain:example.com"})
        with patch.object(m, "get_gsc_service") as api:
            api().sites().list().execute.return_value = {
                "siteEntry": [
                    {"siteUrl": "sc-domain:example.com"},
                    {"siteUrl": "sc-domain:secret.example"},
                ]
            }
            result = await m.list_properties()
            self.assertNotIn("secret", result)
            self.assertEqual(json.loads(result)["count"], 1)
            api.side_effect = ValueError("fake_secret_token")
            failed = await m.get_search_analytics("sc-domain:example.com")
            self.assertNotIn("fake_secret_token", str(failed))
            self.assertTrue(failed.is_error)

    async def test_network_mode_is_ignored(self):
        m = _load_module()
        with (
            patch.dict(os.environ, {"MCP_HOST": "0.0.0.0", "MCP_TRANSPORT": "sse"}),
            patch.object(m.mcp, "run") as run,
            patch("sys.argv", ["gsc-readonly"]),
            patch.object(m.logging, "disable"),
        ):
            m.main()
            run.assert_called_once_with(transport="stdio")


class TestCredentials(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "client.json"
        self.client = {
            "client_id": "123-test.apps.googleusercontent.com",
            "client_secret": "dummy",
            "auth_uri": auth.AUTH_URI,
            "token_uri": auth.TOKEN_URI,
        }
        self.path.write_text(json.dumps({"installed": self.client}))

    def test_no_implicit_credentials_or_relative_paths(self):
        with patch.object(auth, "_vault") as vault:
            for args in [
                (None, None),
                ("test", str(self.path)),
                ("bad/name", None),
                (None, "credentials.json"),
            ]:
                with self.assertRaises(auth.AuthError):
                    auth._credentials(*args)
            vault.assert_not_called()

    def test_only_google_desktop_client(self):
        for key in ("auth_uri", "token_uri"):
            self.path.write_text(
                json.dumps(
                    {"installed": {**self.client, key: "https://invalid.example"}}
                )
            )
            with self.assertRaises(auth.AuthError):
                auth.login("seo", self.path)

    def test_service_account_type_and_endpoint(self):
        data = {
            "type": "service_account",
            "client_email": "test@project.iam.gserviceaccount.com",
            "token_uri": auth.TOKEN_URI,
        }
        with patch.object(
            auth.service_account.Credentials, "from_service_account_info"
        ) as load:
            for extra in [
                {"type": "external_account"},
                {"token_uri": "https://invalid.example"},
            ]:
                self.path.write_text(json.dumps({**data, **extra}))
                with self.assertRaises(auth.AuthError):
                    auth._credentials(None, self.path)
            load.assert_not_called()
            self.path.write_text(json.dumps(data))
            auth._credentials(None, self.path)
            load.assert_called_once_with(data, scopes=auth.SCOPES)

    @patch.object(auth, "_vault")
    @patch.object(auth.InstalledAppFlow, "from_client_config")
    def test_read_only_consent_and_profile_isolation(self, create, vault):
        flow = create.return_value
        flow.run_local_server.return_value.refresh_token = "fixture"
        for scopes in [[], auth.SCOPES + ["extra"]]:
            flow.oauth2session.token = {"scope": scopes}
            with self.assertRaises(auth.AuthError):
                auth.login("seo", self.path)
            vault().set_password.assert_not_called()
        flow.oauth2session.token = {"scope": auth.SCOPES}
        auth.login("seo", self.path)
        self.assertEqual(
            create.call_args.args[1],
            ["https://www.googleapis.com/auth/webmasters.readonly"],
        )
        self.assertTrue(create.call_args.kwargs["autogenerate_code_verifier"])
        self.assertEqual(flow.run_local_server.call_args.kwargs["host"], "127.0.0.1")
        key, user, raw = vault().set_password.call_args.args
        self.assertEqual(json.loads(raw)["refresh_token"], "fixture")
        vault().get_password.return_value = raw
        creds = auth._credentials("seo", None)
        self.assertEqual(creds.scopes, auth.SCOPES)
        self.assertEqual(creds.refresh_token, "fixture")
        auth.logout("seo")
        vault().delete_password.assert_called_once_with(key, user)
        self.assertNotEqual(key, auth._service("other"))
        self.assertEqual([self.path], list(self.path.parent.iterdir()))

    @patch.object(auth, "_credentials")
    def test_static_discovery_no_shared_http_or_refresh_secret(self, load):
        token = load.return_value
        token.expiry = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(
            minutes=30
        )
        token.token = "fixture"
        token.granted_scopes = auth.SCOPES
        session = auth.Session("test", None)
        first, second = session.service(), session.service()
        token.refresh.assert_called_once()
        self.assertIsNot(first._http, second._http)
        self.assertIsNone(first._http.credentials.refresh_token)
        self.assertTrue(first.sites().list().uri.startswith("https://"))
        token.granted_scopes = ["extra"]
        with self.assertRaises(auth.AuthError):
            auth.Session("other", None).service()


class TestPriorities(unittest.IsolatedAsyncioTestCase):
    async def test_complete_windows_components_order_and_missing_rows(self):
        m = _load_module()

        def row(page, clicks, impressions, pos=4):
            return {
                "keys": [page],
                "clicks": clicks,
                "impressions": impressions,
                "position": pos,
            }

        def route(body):
            self.assertEqual(body["dataState"], "final")
            if body["startDate"] == "2026-10-04":
                return {
                    "rows": [
                        row("a", 100, 1000),
                        row("b", 100, 1000),
                        row("c", 120, 2000),
                    ]
                }
            return {
                "rows": [row("b", 50, 500), row("a", 40, 1100, 8), row("new", 1, 5)]
            }

        api = _routed_service(
            route, {"metadata": {"firstIncompleteDate": "2026-11-29"}}
        )
        with patch.object(m, "get_gsc_service", return_value=api):
            result = json.loads(await m.prioritize_pages("sc-domain:example.com"))
        self.assertEqual(
            result["current"], {"startDate": "2026-11-01", "endDate": "2026-11-28"}
        )
        self.assertEqual(result["previous"]["endDate"], "2026-10-31")
        self.assertEqual(result["previous_only"], 1)
        self.assertEqual(result["current_only"], 1)
        a, b = result["priorities"]
        self.assertEqual(
            (
                a["page"],
                a["lost_clicks"],
                a["impression_component"],
                a["ctr_component"],
            ),
            ("a", 60, -10, 70),
        )
        self.assertEqual(b["impression_component"], 50)

    async def test_missing_freshness_fails_closed(self):
        m = _load_module()
        with patch.object(
            m, "get_gsc_service", return_value=_routed_service(lambda body: {})
        ):
            self.assertTrue((await m.prioritize_pages("sc-domain:example.com")).is_error)
            self.assertTrue(
                (await m.prioritize_pages("sc-domain:example.com", 0)).is_error
            )
