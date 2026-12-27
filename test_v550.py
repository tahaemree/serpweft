import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import gsc_ops as ops
from gsc_portfolio import SCHEMA, portfolio

SITE, CLIENT, DIGEST, C1, C2 = "sc-domain:example.org", "acme", "a" * 64, "1" * 40, "2" * 40


def _prov(source="serpweft-ops", exported_at="2026-01-29", digest=DIGEST):
    return {"source": source, "exported_at": exported_at, **({"sha256": digest} if digest else {})}


def _provider(name, mode="export", cost=0.0, currency="USD", site=SITE, client=CLIENT, digest=DIGEST):
    return {
        "provider": name,
        "mode": mode,
        "site": site,
        "client": client,
        "cost": cost,
        "currency": currency,
        "provenance": _prov(f"{name}_export", "2026-01-29", digest),
    }


def _sample():
    return {
        "schema": SCHEMA,
        "site": SITE,
        "client": CLIENT,
        "as_of": "2026-01-30",
        "budget": {"currency": "USD", "limit": 50.0},
        "reports": [
            {
                "id": "w1",
                "site": SITE,
                "client": CLIENT,
                "through": "2026-01-22",
                "commit": C1,
                "alerts": {"through": "2026-01-22", "alerts": [], "baseline": 100, "clicks": 105},
                "review": {"blocking": 0, "commit": C1, "profile": "balanced"},
                "provenance": _prov("serpweft-ops", "2026-01-23"),
                "providers": [
                    _provider("ahrefs", "export", 10.1),
                    _provider("semrush", "mcp_handoff", 5.2),
                ],
            },
            {
                "id": "w2",
                "site": SITE,
                "client": CLIENT,
                "through": "2026-01-29",
                "commit": C2,
                "alerts": {
                    "through": "2026-01-29",
                    "alerts": ["traffic_drop"],
                    "baseline": 100,
                    "clicks": 60,
                },
                "review": {"blocking": 0, "commit": C2, "profile": "balanced"},
                "provenance": _prov("serpweft-ops", "2026-01-29"),
                "providers": [_provider("dataforseo", "mcp_handoff", 4.7)],
            },
        ],
    }


class PortfolioTests(unittest.TestCase):
    def test_valid_trend_budget_and_provenance(self):
        out = portfolio(_sample())
        self.assertEqual(
            (out["schema"], out["site"], out["client"], out["status"]), (SCHEMA, SITE, CLIENT, "fail")
        )
        self.assertEqual(out["policy_violations"], ["traffic_alerts"])
        self.assertEqual((out["trend"]["direction"], out["trend"]["net_click_delta"]), ("down", -45))
        self.assertEqual((out["budget"]["total_cost"], out["budget"]["remaining"]), (20.0, 30.0))
        self.assertTrue(out["budget"]["within_budget"])
        self.assertEqual(
            out["budget"]["by_provider"], {"ahrefs": 10.1, "semrush": 5.2, "dataforseo": 4.7}
        )
        self.assertEqual(out["budget"]["modes"], ["export", "mcp_handoff"])
        self.assertFalse(out["provenance"]["network_fetched"])
        self.assertTrue(out["provenance"]["verified_chain"])
        json.dumps(out, allow_nan=False)

    def test_policy_pass_warn_and_zero_cost(self):
        data = _sample()
        data["reports"][1]["alerts"].update(alerts=[], clicks=120)
        data["reports"][1]["providers"][0]["cost"] = 0
        data["reports"][1]["providers"][0]["provenance"].pop("sha256")
        data["policy"] = {"min_revisions": 2, "max_staleness_days": 3, "require_review_commit": True}
        out = portfolio(data)
        self.assertEqual(
            (out["status"], out["passed"], out["trend"]["direction"]), ("warn", True, "up")
        )
        data["policy"]["require_digest"] = True
        self.assertIn("provenance_digests", portfolio(data)["policy_violations"])

    def test_tenant_isolation_and_schema(self):
        for mut in (
            lambda d: d["reports"][1].__setitem__("site", "https://example.org/"),
            lambda d: d["reports"][1].__setitem__("client", "other-client"),
            lambda d: d["reports"][0]["providers"][0].__setitem__("site", "sc-domain:other.org"),
            lambda d: d["reports"][0]["providers"][0].__setitem__("client", "other-client"),
            lambda d: d.__setitem__("extra", 1),
            lambda d: d["reports"][0]["review"].__setitem__("commit", C2),
            lambda d: d["reports"][0]["alerts"].__setitem__("through", "2026-01-21"),
            lambda d: d["reports"][0]["alerts"].__setitem__("alerts", [{}]),
            lambda d: d["reports"][0].__setitem__("site", "sc-domain:*.example.org"),
        ):
            data = _sample()
            mut(data)
            with self.assertRaises(ValueError):
                portfolio(data)

    def test_budget_costs_and_secrets(self):
        over = _sample()
        over["policy"] = {"allow_traffic_drop": True}
        over["budget"]["limit"] = 19.99
        self.assertIn("budget", portfolio(over)["policy_violations"])
        for mut in (
            lambda d: d["reports"][0]["providers"][0].__setitem__("cost", -0.01),
            lambda d: d["reports"][0]["providers"][0].pop("cost"),
            lambda d: d["reports"][0]["providers"][0].__setitem__("cost", True),
            lambda d: d["reports"][0]["providers"][0].__setitem__("cost", float("nan")),
            lambda d: d["reports"][0]["providers"][0].__setitem__("currency", "EUR"),
            lambda d: d["reports"][0]["providers"][0].__setitem__("provider", "unknown"),
            lambda d: d["reports"][0].__setitem__("api_key", "secret"),
            lambda d: d["reports"][0]["provenance"].__setitem__("source", "https://example.org/x"),
        ):
            data = _sample()
            mut(data)
            with self.assertRaises(ValueError):
                portfolio(data)

    def test_cli_registration_and_mismatch_warn(self):
        data = _sample()
        data["reports"][1]["alerts"]["alerts"] = ["traffic_drop", "blocking_regression"]
        gates = {g["code"]: g["status"] for g in ops.COMMANDS["portfolio"](data)["gates"]}
        self.assertEqual(gates["alert_review_mismatch"], "warn")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.json"
            path.write_text(json.dumps(_sample()), encoding="utf-8")
            with (
                patch("sys.argv", ["serpweft-ops", "portfolio", str(path)]),
                patch("builtins.print") as out,
            ):
                ops.main()
            self.assertEqual(json.loads(out.call_args.args[0])["schema"], SCHEMA)
            path.write_text(json.dumps(dict(_sample(), client="BAD!")), encoding="utf-8")
            with patch("sys.argv", ["serpweft-ops", "portfolio", str(path)]), patch("sys.stderr"):
                with self.assertRaises(SystemExit) as exc:
                    ops.main()
            self.assertEqual(exc.exception.code, 2)


class MultiSite(unittest.TestCase):
    def test_isolate(self):
        from gsc_portfolio import sites

        a = _sample()
        b = json.loads(json.dumps(a).replace(a["site"], "sc-domain:example.net"))
        data = dict(client=a["client"], properties=[a, b])
        self.assertEqual(len(sites(data)["sites"]), 2)
        b["client"] = "other"
        with self.assertRaises(ValueError):
            sites(data)
