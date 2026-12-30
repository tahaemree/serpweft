import json
import os
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def example(name):
    return json.loads(Path("examples", name + ".json").read_bytes())


class Identity(unittest.TestCase):
    def test_case(self):
        from gsc_competition import market_history

        p = example("market-history")
        self.assertEqual(
            market_history(p)["opportunities"],
            market_history(dict(p, competitors=["Example.NET"]))["opportunities"],
        )

    def test_panel(self):
        from gsc_visibility import geo_import

        p = example("geo-track")
        self.assertTrue(geo_import(p, [dict(p, domain="Example.ORG", brand="EXAMPLE")]))
        with self.assertRaises(ValueError):
            geo_import(p, [dict(p, domain="other.org")])


class Preflight(unittest.TestCase):
    def test_gap(self):
        from gsc_competition import market_history

        d = example("market-history")
        d["exports"][1]["as_of"] = d["as_of"] = "2026-01-04"
        r = next(s for s in market_history(d)["series"] if s["host"] == "example.org")
        self.assertIsNone(r["change"])
        self.assertEqual(r["observed_change"], 3)

    def test_redirect(self):
        from gsc_live import crawl

        url = "https://example.org/"
        with (
            patch.dict(os.environ, SERPWEFT_WATCH_HOSTS="example.org"),
            patch("time.sleep"),
            patch(
                "gsc_live.request",
                side_effect=[(404, Message(), ""), (301, Message(), "")],
            ),
        ):
            report = crawl(
                dict(authorized=True, host="example.org", seeds=[url], budget=3)
            )
        self.assertEqual(report["pages"][url]["state"], "redirect_missing_location")

    def test_mapping(self):
        from hashlib import sha256

        from gsc_release import rehearse

        plan = dict(
            tasks=[dict(source="a")],
            unresolved=[],
            skipped=0,
            next_step="human_review",
            scope=dict(mapping="bad", origin="https://example.org", framework="static"),
        )
        raw = b'{"a":"new"}'
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("subprocess.check_output") as runner,
        ):
            hook = Path(tmp) / "hook.py"
            hook.write_text("pass")
            with self.assertRaisesRegex(ValueError, "mapping"):
                rehearse(
                    Path.cwd(),
                    plan,
                    raw,
                    ["a"],
                    sha256(raw).hexdigest(),
                    hook,
                    recheck=True,
                )
            runner.assert_not_called()


class Shared(unittest.TestCase):
    def test_coverage(self):
        from gsc_workspace import compare_plans

        t = dict(source="template", shared=True, routes=["/a", "/b"], priority="P1")
        b = dict(
            tasks=[t],
            sources={"template": "old"},
            scope={},
            evidence={
                "/a": [["title", ""]],
                "/b": [["title", ""]],
                "/c": [["unverified_link", "/a"]],
            },
            unresolved=[],
            skipped=0,
            sitemap=[],
        )
        a = dict(
            b,
            tasks=[],
            sources={"template": "new"},
            evidence={k: [] for k in b["evidence"]},
        )
        result = compare_plans(b, a)
        self.assertFalse(result["reasons"])
        self.assertEqual(len(result["side_cleared"]), 1)
        t["routes"] = ["/a"]
        self.assertIn("unverified_improvement", compare_plans(b, a)["reasons"])


class Stability(unittest.TestCase):
    def test_window(self):
        from unittest.mock import MagicMock

        from gsc_capture import _settle

        page = MagicMock(url="site")
        page.evaluate_handle.return_value.evaluate.return_value = [0, "true"]
        state = {"serial": 1, "pending": {1}}
        self.assertEqual(
            _settle(page, 3750, float("inf"), "site", True, 12500, state),
            (12500, 0, False),
        )
        state["pending"].clear()
        self.assertEqual(
            _settle(page, 3750, float("inf"), "site", True, 12500, state),
            (12500, 0, True),
        )


class Rendered(unittest.TestCase):
    def test_bound_queue(self):
        from hashlib import sha256

        from gsc_live import crawl

        url = "https://example.org/"
        h = Message()
        h["Content-Type"] = "text/html"
        body = "<title>Home</title>"
        dom = (
            body
            + '<a href="/a">A</a><a href="/b" rel="nofollow">B</a><a href="https://example.net/">Off</a>'
        )

        def run(digest):
            with (
                patch.dict(os.environ, SERPWEFT_WATCH_HOSTS="example.org"),
                patch("time.sleep"),
                patch("gsc_live.request", return_value=(200, h, body)),
            ):
                return crawl(
                    dict(
                        host="example.org",
                        seeds=[url],
                        budget=4,
                        authorized=True,
                        renders={url: dict(html_sha256=digest, dom=dom)},
                    )
                )

        self.assertEqual(
            set(run(sha256(body.encode()).hexdigest())["pages"]), {url, url + "a"}
        )
        drift = run("0" * 64)
        self.assertEqual(list(drift["pages"]), [url])
        self.assertTrue(drift["incomplete"])


class Approved(unittest.IsolatedAsyncioTestCase):
    async def test_one_use(self):
        from hashlib import sha256

        from test_gsc_server import _load_module

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp).resolve() / "job.json"
            p.write_text(
                json.dumps(
                    dict(
                        host="example.com",
                        budget=3,
                        seeds=["https://example.com/"],
                        authorized=True,
                    )
                )
            )
            with (
                patch.dict(
                    os.environ,
                    SERPWEFT_CRAWL_JOB=str(p),
                    SERPWEFT_CRAWL_SHA256=sha256(p.read_bytes()).hexdigest(),
                    SERPWEFT_WATCH_HOSTS="example.com",
                    SERPWEFT_CRAWL_REPORT=str(p.with_name("out.json")),
                ),
                patch(
                    "gsc_live.crawl",
                    return_value=dict(
                        requests=2, incomplete=False, pending=0, stop=None
                    ),
                ) as call,
            ):
                mod = _load_module()
                tool = next(
                    t
                    for t in await mod.mcp.list_tools()
                    if t.name == "run_approved_crawl"
                )
                self.assertFalse(tool.annotations.read_only_hint)
                await mod.run_approved_crawl("sc-domain:other.com")
                call.assert_not_called()
                result = await mod.run_approved_crawl("sc-domain:example.com")
                self.assertEqual(result["requests"], 2)
                await mod.run_approved_crawl("sc-domain:example.com")
                call.assert_called_once()


class Markets(unittest.TestCase):
    def test_changes(self):
        from gsc_competition import market_history

        p = example("market-history")
        p.pop("competitors")
        for day in p["exports"]:
            day.update(country="TR", city="Ankara")
        p["exports"][0]["backlinks"] = [
            {"Domain": "links.org", "Target": "example.org"}
        ]
        p["exports"][1]["backlinks"] = [
            {"Domain": "links.org", "Target": "example.org", "Lost": True}
        ]
        row = market_history(p)["timeline"][-1]
        self.assertEqual(row["referring_domains"]["reported_losses"]["count"], 1)
        self.assertEqual(row["rivals"][0]["host"], "example.net")
        p["exports"][0]["city"] = "Bursa"
        with self.assertRaises(ValueError):
            market_history(p)


class Engines(unittest.TestCase):
    def test_gemini(self):
        from gsc_live import geo_sample
        from gsc_visibility import geo_track

        p = example("gemini-sample")
        p["competitors"] = [dict(domain="example.net", brand="Rival")]
        part = dict(
            type="text",
            text="Example and Rival",
            annotations=[dict(type="url_citation", url="https://example.net/")],
        )
        raw = dict(
            status="completed",
            steps=[
                dict(type="google_search_result"),
                dict(type="model_output", content=[part]),
            ],
        )
        with (
            patch.dict(os.environ, SERPWEFT_GEMINI_KEY="demo-key"),
            patch("gsc_live._reserve", return_value={}),
            patch(
                "gsc_live.request", return_value=(200, None, json.dumps(raw))
            ) as http,
        ):
            panel = geo_sample(dict(p, execute=True))
            self.assertEqual(http.call_args.args[2]["x-goog-api-key"], "demo-key")
            gap = geo_track(panel)["citation_gaps"]["sample"][0]
            self.assertEqual(gap["source"], "gemini-api")
            self.assertTrue(gap["brand_mentioned"])
            self.assertEqual(len(gap["answer_sha256"]), 64)
        with self.assertRaises(ValueError):
            geo_sample(dict(p, start="2026-01-01"))


class Editorial(unittest.TestCase):
    def test_similarity(self):
        from gsc_verify import content_map

        p = example("editorial")
        first, second = content_map(p)["pages"]
        self.assertTrue(first["review_freshness"])
        self.assertEqual(first["missing_concepts"], ["kavurma"])
        self.assertEqual(second["semantic_review"]["action"], "review_consolidation")
        p["pages"][1]["intentional"] = True
        self.assertEqual(
            content_map(p)["pages"][1]["semantic_review"]["action"], "keep_distinct"
        )
        p["pages"][1]["embedding"] = [1]
        with self.assertRaises(ValueError):
            content_map(p)


class Monitoring(unittest.TestCase):
    def test_recurrence(self):
        from gsc_live import pulse, pulse_history

        url = "https://example.org/"
        h = Message()
        h["Content-Type"] = "text/html"
        body = '<meta name="robots" content="noindex">'
        it = iter([body, "<h1>Normal</h1>", body])

        def get(u, headers):
            return (404, h, "") if u.endswith("robots.txt") else (200, h, next(it))

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(
                os.environ,
                SERPWEFT_PULSE_DB=str(Path(tmp).resolve() / "pulse.db"),
                SERPWEFT_WATCH_HOSTS="example.org",
            ),
            patch("gsc_live.request", get),
            patch("time.sleep"),
        ):
            for t in [100, 160, 220]:
                pulse(
                    dict(
                        host="example.org",
                        authorized=True,
                        interval_seconds=60,
                        pages=[dict(url=url, indexable=True, canonical=None)],
                    ),
                    now=t,
                )
            result = pulse_history(dict(url=url, authorized=True))
            self.assertEqual(result["repeated"], ["index_intent"])
            self.assertEqual(result["priority"], "P0")
            self.assertIn("headings", result["revisions"][1]["changed"])
            with self.assertRaises(ValueError):
                pulse_history(dict(url="https://example.net/", authorized=True))


class AgentFlow(unittest.TestCase):
    def test_draft(self):
        from hashlib import sha256

        from gsc_release import autopilot

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            root = base / "project"
            root.mkdir()
            source = root / "index.html"
            body = b'<title>Old</title><meta name="robots" content="noindex">'
            source.write_bytes(body)
            args = SimpleNamespace(
                root=root,
                base="https://example.org",
                allow_source=["index.html"],
                public=None,
                traffic=None,
                sources=None,
                output=base / "out",
                candidate=None,
                trusted_check=None,
                approve_sha256=None,
                edits=base / "edits.json",
            )
            args.edits.write_text(
                json.dumps(
                    {
                        "index.html": dict(
                            before="noindex",
                            after="index",
                            sha256=sha256(body).hexdigest(),
                        )
                    }
                )
            )
            result = autopilot(args)
            self.assertEqual(result["next_step"], "approve_candidate")
            self.assertTrue((args.output / "candidate.json").is_file())
            self.assertEqual(source.read_bytes(), body)
            self.assertFalse((args.output / "PR.md").exists())
            page = (args.output / "index.html").read_text(encoding="utf8")
            self.assertIn("Review the candidate", page)
            self.assertNotIn("<title>Old</title>", page)
            self.assertEqual(
                sha256((args.output / "index.html").read_bytes()).hexdigest(),
                result["files"]["index.html"],
            )
            with self.assertRaises(ValueError):
                autopilot(args)
            from gsc_server import _local_review

            path = args.output / "plan.json"
            original = path.read_bytes()
            reviewed = json.loads(original)
            shared = "layout.html"
            reviewed["sources"][shared] = "a" * 64
            reviewed["tasks"].append(
                dict(
                    source=shared,
                    sha256="a" * 64,
                    priority="P1",
                    routes=["/"],
                    ownership={"/": "shared"},
                )
            )
            reviewed["shared_templates"][shared] = {"affected_urls": [args.base + "/"]}
            path.write_text(json.dumps(reviewed))
            with patch.dict(os.environ, {"SERPWEFT_PLAN": str(path)}, clear=True):
                self.assertEqual(
                    len(_local_review(args.base + "/", args.base + "/", 28)["sources"]),
                    2,
                )
                reviewed["shared_templates"][shared]["affected_urls"] = []
                path.write_text(json.dumps(reviewed))
                with self.assertRaisesRegex(ValueError, "Shared coverage"):
                    _local_review(args.base + "/", args.base + "/", 28)
            path.write_bytes(original)
            args.edits = None
            args.candidate = args.output / "candidate.json"
            args.approve_sha256 = result["candidate_sha256"]
            args.trusted_check = args.output.parent / "check.py"
            args.output = args.output.parent / "stale"
            source.write_bytes(body + b" ")
            with self.assertRaisesRegex(ValueError, "Reviewed plan changed"):
                autopilot(args)


class Independent(unittest.TestCase):
    def test_paired_only(self):
        from gsc_ops import pilot

        rows = [
            dict(
                project=str(i % 5),
                pr=str(i),
                reviewer="a",
                second_reviewer="b",
                production=True,
                seconds=1,
                rolled_back=False,
                followup="measured",
                labels=[
                    dict(
                        id=str(j),
                        rule="index",
                        critical=True,
                        verdict="confirmed",
                        second_verdict="confirmed",
                    )
                    for j in range(5)
                ],
            )
            for i in range(100)
        ]

        def check():
            return pilot(dict(reviews=rows))["independent_gate"]

        self.assertEqual(check()["decision"], "review_candidate")
        rows[0]["simulated"] = True
        self.assertIn("labels", check()["unmet"])
        rows[0].pop("simulated")
        rows[0]["labels"][0].pop("second_verdict")
        self.assertIn("paired", check()["unmet"])
        rows[0]["production"] = False
        self.assertIn("labels", check()["unmet"])
        rows[1]["followup"] = "pending"
        self.assertIn("followup", check()["unmet"])
