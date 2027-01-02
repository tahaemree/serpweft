import unittest
from email.message import Message


class Contracts(unittest.TestCase):
    def test_missing_redirect(self):
        from gsc_live import observe

        u = "https://example.org/"
        target = dict(
            url=u,
            canonical=None,
            indexable=True,
            expected_final=u + "pricing",
            max_redirects=2,
        )
        self.assertIn(
            "unexpected_redirect",
            observe(target, fetch=lambda x: (200, Message(), "<title>Offers</title>")),
        )

    def test_provider(self):
        from gsc_live import ENDPOINTS, normalize_provider

        row = dict(target="example.org", backlinks=101, refdomains=12)

        def norm(rows):
            return normalize_provider(
                dict(
                    target="example.org",
                    provider="seranking",
                    endpoint=ENDPOINTS["seranking"],
                    fetched_at="2026-01-01T00:00:00Z",
                    result=dict(summary=rows),
                )
            )

        other = dict(row, target="other.org", backlinks=0)
        self.assertEqual([m["value"] for m in norm([other, row])["metrics"]], [101, 12])
        for rows in [[other], [row, row], [], None]:
            with self.assertRaises(ValueError):
                norm(rows)


class Markets(unittest.TestCase):
    def test_separate_evidence(self):
        from gsc_competition import competition
        from pathlib import Path
        import json

        data = json.loads(Path("examples/market-history.json").read_bytes())
        for item, (provider, volume, kd) in zip(
            data["exports"], [("ahrefs", 100000, 95), ("semrush", 100, 5)]
        ):
            item.update(
                provider=provider,
                backlinks=[],
                as_of=data["as_of"],
                keywords=[
                    dict(
                        keyword="beans",
                        domain="example.net",
                        position=3,
                        volume=volume,
                        KD=kd,
                    )
                ],
            )
        found = competition(data)["findings"]
        self.assertEqual(
            {(r["provider"], r["search_volume"], r["difficulty"]) for r in found},
            {("ahrefs", 100000, 95), ("semrush", 100, 5)},
        )
        self.assertTrue(all(r["priority"] < 70 for r in found))


class Scope(unittest.TestCase):
    def test_heading_scope(self):
        from gsc_page import inspect_markup

        def skip(markup):
            return any(
                f["code"] == "heading_level_skipped"
                for f in inspect_markup("https://example.org/", markup)[0]["findings"]
            )

        self.assertFalse(
            skip("<h2>Consent</h2><main><h1>Product</h1></main><h4>Footer</h4>")
        )
        self.assertTrue(skip("<main><h1>Product</h1><h3>Plans</h3></main>"))
        self.assertTrue(skip("<h1>Product</h1><h3>Plans</h3>"))

    def test_scope(self):
        from gsc_evidence import render_review
        import json
        from pathlib import Path

        d = json.loads(Path("examples/render-review.json").read_bytes())
        pages = d["crawl"]["pages"]
        d["sitemap_scope"] = list(pages)
        pages["https://example.org/login"] = dict(state="observed")
        self.assertFalse(render_review(d)["partial"])
        d["sitemap_scope"].append("https://example.org/unknown")
        with self.assertRaises(ValueError):
            render_review(d)


class Browser(unittest.TestCase):
    def test_policy(self):
        from gsc_browser import _asset, browser_crawl

        with self.assertRaises(ValueError):
            browser_crawl({"authorized": True})
        origin = "https://example.org"
        with self.assertRaisesRegex(ValueError, "numeric"):
            browser_crawl(
                dict(
                    host="example.org",
                    seeds=[origin],
                    authorized=True,
                    execute_scripts=True,
                    budget=1,
                    probes={origin: [dict(id="name", number="abc", expect="ok")]},
                )
            )
        self.assertTrue(_asset(origin, origin + "/dist/main.js", "script"))
        for path in ["/../x.js", "/api", "/a.js?q=1", ".example.com/a.js"]:
            self.assertFalse(_asset(origin, origin + path, "script"))

    def test_device_discovery(self):
        from gsc_live import crawl
        from unittest.mock import patch
        import os

        u = "https://example.org/"
        h = Message()
        h["Content-Type"] = "text/html"

        def render(url, html, rules):
            return {
                device: dict(
                    dom='<a href="/next">Next</a>',
                    blocked=[],
                    changes=["link_targets"],
                    layout=dict(overflow=False),
                )
                for device in ("desktop", "mobile")
            }

        with (
            patch.dict(os.environ, SERPWEFT_WATCH_HOSTS="example.org"),
            patch("time.sleep"),
            patch(
                "gsc_live.request",
                side_effect=lambda url: (
                    200,
                    h,
                    "" if url.endswith("robots.txt") else "<title>Test</title>",
                ),
            ),
        ):
            result = crawl(
                dict(host="example.org", authorized=True, seeds=[u], budget=3),
                renderer=render,
            )
        self.assertIn(u + "next", result["pages"])
        self.assertTrue(result["pages"][u]["browser_review"])


class Resume(unittest.TestCase):
    def test_interrupt_and_diff(self):
        from gsc_live import crawl, crawl_diff
        import os, tempfile
        from unittest.mock import patch
        from pathlib import Path

        u = "https://example.org/"
        h = Message()
        h["Content-Type"] = "text/html"
        calls = []

        def get(url):
            calls.append(url)
            if len(calls) == 3:
                raise KeyboardInterrupt
            return (200, h, "" if url.endswith("robots.txt") else "<title>A</title>")

        spec = dict(
            authorized=True,
            host="example.org",
            seeds=[u, u + "x"],
            budget=4,
            checkpoint_every=1,
            run_id="q",
        )
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(
                os.environ,
                SERPWEFT_WATCH_HOSTS="example.org",
                SERPWEFT_CRAWL_DB=str(Path(tmp) / "q.db"),
            ),
            patch("gsc_live.request", side_effect=get),
            patch("time.sleep"),
        ):
            with self.assertRaises(KeyboardInterrupt):
                crawl(spec)
            report = crawl(spec)
            self.assertEqual(calls.count(u), 1)
            self.assertEqual(len(report["pages"]), 2)
            after = dict(
                report, pages={u: dict(state="http_error", status=410)}, incomplete=True
            )
            diff = crawl_diff(dict(before=report, after=after))
            self.assertEqual(
                [r["status"] for r in diff["rows"]], ["missing", "unverified"]
            )


class Backlinks(unittest.TestCase):
    def test_summary_contracts(self):
        from gsc_live import normalize_provider, ENDPOINTS, provider

        for name, raw in [
            ("ahrefs_backlinks", dict(metrics=dict(live=7, live_refdomains=3))),
            (
                "dataforseo_backlinks",
                dict(
                    status_code=20000,
                    tasks=[
                        dict(
                            status_code=20000,
                            result=[
                                dict(
                                    target="example.org",
                                    backlinks=7,
                                    referring_domains=3,
                                )
                            ],
                        )
                    ],
                ),
            ),
        ]:
            item = dict(
                target="https://example.org/",
                provider=name,
                as_of="2026-01-01",
                estimated_cents=10,
                budget_cents=10,
            )
            self.assertEqual(provider(item)["requests"], 0)
            result = normalize_provider(
                dict(
                    item,
                    endpoint=ENDPOINTS[name],
                    result=raw,
                    fetched_at="2026-01-01T00:00:00Z",
                )
            )
            self.assertEqual([m["value"] for m in result["metrics"]], [7, 3])
        with self.assertRaises(ValueError):
            normalize_provider(
                dict(
                    item,
                    target="https://wrong.org/",
                    endpoint=ENDPOINTS[name],
                    result=raw,
                    fetched_at="2026-01-01T00:00:00Z",
                )
            )


class Competitors(unittest.TestCase):
    def test_day(self):
        from gsc_competition import market_history
        import json
        from pathlib import Path

        d = json.loads(Path("examples/market-history.json").read_bytes())
        rows = d["exports"][0]["keywords"]
        rows.append(dict(rows[0], url="https://example.org/coffee", position=2))
        a, b = market_history(d)["timeline"]
        self.assertEqual(
            a["rank_bands"]["example.org"], dict(top3=1, top10=1, observed=1)
        )
        self.assertEqual(a["competing_url_count"], 1)
        self.assertGreaterEqual(b["ranked_pages"]["absent_since_previous"]["count"], 1)


class MoreEngines(unittest.TestCase):
    def test_grounding(self):
        import json, os
        from pathlib import Path
        from unittest.mock import patch
        from gsc_live import geo_sample

        u = "https://example.org/"
        for provider, model, raw in [
            (
                "anthropic",
                "claude-sonnet-4-6",
                dict(
                    stop_reason="end_turn",
                    content=[
                        dict(
                            type="text",
                            text="Acme",
                            citations=[dict(type="web_search_result_location", url=u)],
                        )
                    ],
                ),
            ),
            (
                "perplexity",
                "sonar",
                dict(
                    choices=[dict(finish_reason="stop", message=dict(content="Acme"))],
                    citations=[u],
                ),
            ),
        ]:
            job = json.loads(Path("examples/geo-sample.json").read_bytes())
            job.update(provider=provider, model=model, brand_aliases=["Acme"])
            self.assertEqual(geo_sample(job)["requests"], 0)
            with (
                patch.dict(
                    os.environ, {"SERPWEFT_" + provider.upper() + "_KEY": "demo-key"}
                ),
                patch("gsc_live._reserve", return_value={}),
                patch("gsc_live.request", return_value=(200, None, json.dumps(raw))),
            ):
                row = geo_sample(dict(job, execute=True))["observations"][0]
                self.assertIn("example", row["mentions"])
                self.assertEqual(row["citations"], [u])


class Intent(unittest.TestCase):
    def test_sections(self):
        from gsc_evidence import intent_audit
        from pathlib import Path
        import json

        d = json.loads(Path("examples/intent.json").read_bytes())
        a = intent_audit(d)["pairs"][0]
        self.assertEqual(
            (a["overlap"], a["shared_queries"], a["repeated_sections"]), (1, 1, 1)
        )
        d["pages"][0]["html"] = "<nav>word " * 50
        self.assertTrue(intent_audit(d)["partial"])
        d["pages"][0]["url"] = "https://other.org/"
        with self.assertRaises(ValueError):
            intent_audit(d)


class Isolation(unittest.TestCase):
    def test_restrictions(self):
        import subprocess
        from pathlib import Path
        from unittest.mock import patch
        from gsc_release import _verify_copy

        with patch("subprocess.run") as run:
            with self.assertRaises(ValueError):
                _verify_copy(Path.cwd(), Path("test.py"), "latest")
            run.assert_not_called()
            run.return_value.returncode = 19
            self.assertEqual(
                _verify_copy(Path.cwd(), Path("test.py"), "sha256:" + "1" * 64)[
                    "exit_code"
                ],
                19,
            )
            cmd = run.call_args.args[0]
            for flag in [
                "--pull=never",
                "--network=none",
                "--cap-drop=ALL",
                "--read-only",
            ]:
                self.assertIn(flag, cmd)
            run.side_effect = subprocess.TimeoutExpired("check", 600)
            self.assertEqual(
                _verify_copy(Path.cwd(), Path("test.py"), None)["diagnostic"],
                "verifier_timeout",
            )


class Studio(unittest.TestCase):
    def test_private(self):
        from gsc_dashboard import review_center
        from gsc_evidence import intent_audit
        import json
        from pathlib import Path

        d = json.loads(Path("examples/intent.json").read_bytes())
        d["pages"][0]["url"] = "https://example.org/</script><script>hello"
        item = dict(intent=intent_audit(d))
        page = review_center(dict(language="tr", projects=[item]))
        self.assertNotIn("</script><script>", page)
        self.assertNotIn("Scan a receipt", page)
        self.assertIn("Content-Security-Policy", page)
        with self.assertRaises(ValueError):
            review_center(dict(projects=[dict(item, crawl=dict(host="other.org"))]))


class SignedReviews(unittest.TestCase):
    def test_signatures(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from gsc_ops import field_gate
        from unittest.mock import patch
        from pathlib import Path
        import tempfile, os, json

        keys = {name: Ed25519PrivateKey.generate() for name in ["first", "next"]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "keys.json"
            path.write_text(
                json.dumps(
                    {
                        k: v.public_key().public_bytes_raw().hex()
                        for k, v in keys.items()
                    }
                )
            )
            with patch.dict(os.environ, SERPWEFT_REVIEW_KEYS=str(path)):
                row = dict(
                    project="demo",
                    pr="22",
                    commit="a" * 40,
                    reviewer="first",
                    second_reviewer="next",
                    production=True,
                    simulated=False,
                    deployed_on="2025-01-01",
                    measured_on="2025-01-29",
                    followup="measured",
                    rolled_back=False,
                    seconds=5,
                    labels=[
                        dict(
                            id="x",
                            rule="robots",
                            verdict="confirmed",
                            second_verdict="confirmed",
                            critical=True,
                        )
                    ],
                )

                def sign():
                    message = (
                        b"serpweft-review-v1\n"
                        + json.dumps(
                            {k: v for k, v in row.items() if k != "signatures"},
                            sort_keys=True,
                            separators=(",", ":"),
                        ).encode()
                    )
                    row["signatures"] = {
                        n: k.sign(message).hex() for n, k in keys.items()
                    }

                sign()
                result = field_gate(dict(reviews=[row]))
                self.assertEqual(result["decision"], "hold")
                self.assertEqual(result["verified_reviews"], 1)
                row["seconds"] = 99
                with self.assertRaisesRegex(ValueError, "changed"):
                    field_gate(dict(reviews=[row]))
                row["measured_on"] = "2025-01-28"
                sign()
                with self.assertRaisesRegex(ValueError, "Incomplete"):
                    field_gate(dict(reviews=[row]))


class Integrated(unittest.TestCase):
    def test_handoff(self):
        import json, tempfile, os
        from unittest.mock import patch
        from pathlib import Path
        from types import SimpleNamespace
        from gsc_release import autopilot
        from gsc_server import _local_review

        origin = "https://example.org"
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            root = folder / "project"
            root.mkdir()
            files = ["index.html", "shop.html"]
            for file in files:
                (root / file).write_text(
                    "<title>Shop</title><main><h1>Shop</h1><p>"
                    + "same words " * 30
                    + "</p></main>"
                )
            signals = folder / "signals.json"
            signals.write_text(
                json.dumps(
                    dict(
                        origin=origin,
                        queries={
                            "/": ["privatesample"],
                            "/shop.html": ["privatesample"],
                        },
                    )
                )
            )
            args = SimpleNamespace(
                root=root,
                base=origin,
                output=folder / "out",
                studio=True,
                signals=signals,
                allow_source=files,
                language="tr",
                public=None,
                traffic=None,
                sources=None,
                edits=None,
                candidate=None,
                approve_sha256=None,
                trusted_check=None,
            )
            result = autopilot(args)
            self.assertEqual(result["intent_pairs"], 1)
            path = args.output / "intent.json"
            self.assertNotIn("privatesample", path.read_text())
            self.assertNotIn(
                "privatesample",
                (args.output / "studio.html").read_text(encoding="utf8"),
            )
            with patch.dict(
                os.environ,
                {
                    "SERPWEFT_PLAN": str(args.output / "plan.json"),
                    "SERPWEFT_INTENT": str(path),
                },
                clear=True,
            ):
                peer = _local_review(origin + "/", origin + "/", 28)["history"][
                    "intent"
                ]["peers"][0]
                self.assertEqual(peer["shared_queries"], 1)
                data = json.loads(path.read_bytes())
                data["plan_sha256"] = "0" * 64
                path.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    _local_review(origin + "/", origin + "/", 28)
