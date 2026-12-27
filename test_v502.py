"""Offline unittest coverage for stage 502 deployment checks."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import gsc_deployment as d
import gsc_ops as ops
from gsc_verify import compare, scan

BASE = "https://example.org/"


class Stage502DeploymentChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.before = self.root / "before"
        self.after = self.root / "after"
        self.before.mkdir()
        self.after.mkdir()

    def write_pages(self, folder, pages):
        for rel, html in pages.items():
            path = folder / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(html, encoding="utf8")
        return scan(folder, BASE)

    def make_args(self, *, deployment=None, redirects=None, headers=None):
        return SimpleNamespace(
            before=self.before,
            after=self.after,
            deployment=deployment,
            redirects=redirects,
            headers=headers,
        )

    def test_robots_googlebot_specificity_and_merging(self):
        pages = {
            "index.html": "<title>Home</title>",
            "admin/index.html": "<title>Admin</title>",
            "private/secret.html": "<title>Secret</title>",
            "private/public.html": "<title>Public</title>",
        }
        old = self.write_pages(self.before, pages)
        new = self.write_pages(self.after, pages)
        robots = self.after / "robots.txt"

        # Googlebot group with Allow: / overrides global wildcard disallow.
        robots.write_text("User-agent: *\nDisallow: /\n\nUser-agent: Googlebot\nAllow: /\n", encoding="utf8")
        result = compare(old, new)
        d.check(self.make_args(), result, old, new)
        self.assertEqual(result["regressions"], [])

        # Empty Disallow: in Googlebot group still overrides *.
        robots.write_text("User-agent: *\nDisallow: /\n\nUser-agent: Googlebot\nDisallow:\n", encoding="utf8")
        result = compare(old, new)
        d.check(self.make_args(), result, old, new)
        self.assertEqual(result["regressions"], [])

        # Googlebot group preceding * still takes precedence.
        robots.write_text(
            "User-agent: Googlebot\nDisallow: /admin/\n\nUser-agent: *\nDisallow: /\n",
            encoding="utf8",
        )
        result = compare(old, new)
        d.check(self.make_args(), result, old, new)
        self.assertEqual(
            [(r["code"], r.get("target")) for r in result["regressions"]],
            [("robots_disallowed", "/admin/")],
        )

        # Sub-crawler groups (Googlebot-Image, Googlebot-News) do not override *.
        robots.write_text(
            "User-agent: *\nDisallow: /\n\nUser-agent: Googlebot-Image\nAllow: /\n\nUser-agent: Googlebot-News\nDisallow:\n",
            encoding="utf8",
        )
        result = compare(old, new)
        d.check(self.make_args(), result, old, new)
        self.assertEqual([r["code"] for r in result["regressions"]], ["robots_global_block"])

        # Shared Googlebot + * group applies Disallow: / (including comment/Sitemap lines).
        robots.write_text(
            "User-agent: Googlebot\n# keep grouped\nSitemap: https://example.org/sitemap.xml\nUser-agent: *\nDisallow: /\n",
            encoding="utf8",
        )
        result = compare(old, new)
        d.check(self.make_args(), result, old, new)
        self.assertEqual([r["code"] for r in result["regressions"]], ["robots_global_block"])

        # Separate Googlebot groups merge rules.
        robots.write_text(
            "User-agent: Googlebot\nDisallow: /private/\n\nUser-agent: Bingbot\nDisallow: /\n\n"
            "User-agent: Googlebot\nAllow: /private/public.html\n",
            encoding="utf8",
        )
        result = compare(old, new)
        d.check(self.make_args(), result, old, new)
        self.assertEqual(
            [(r["code"], r.get("target")) for r in result["regressions"]],
            [("robots_disallowed", "/private/secret.html")],
        )

    def test_robots_allow_precedence_wildcards_end_anchor_and_unicode(self):
        pages = {
            "index.html": "<title>Home</title>",
            "about/index.html": "<title>About</title>",
            "docs/report.pdf.html": "<title>Report HTML</title>",
            "docs/a.pdf": "<title>PDF</title>",
            "docs/b.html": "<title>B</title>",
            "ürün/index.html": "<title>Urun</title>",
            "a/b": "<title>Slash</title>",
        }
        old = self.write_pages(self.before, pages)
        new = self.write_pages(self.after, pages)
        robots = self.after / "robots.txt"

        # Tie goes to Allow regardless of rule order.
        for body in (
            "User-agent: Googlebot\nDisallow: /\nAllow: /\n",
            "User-agent: Googlebot\nAllow: /\nDisallow: /\n",
        ):
            robots.write_text(body, encoding="utf8")
            result = compare(old, new)
            d.check(self.make_args(), result, old, new)
            self.assertEqual(result["regressions"], [])

        # Pattern length precedence: /* (len 2) beats / (len 1).
        robots.write_text("User-agent: Googlebot\nDisallow: /*\nAllow: /\n", encoding="utf8")
        self.assertTrue(d.blocked(self.after))

        # Global block with Allow exception flags global block and only blocked routes.
        robots.write_text("User-agent: *\nDisallow: /\nAllow: /$\nAllow: /docs/\n", encoding="utf8")
        result = compare(old, new)
        d.check(self.make_args(), result, old, new)
        codes = {(r["code"], r.get("target")) for r in result["regressions"]}
        self.assertIn(("robots_global_block", None), codes)
        self.assertIn(("robots_disallowed", "/about/"), codes)
        self.assertNotIn(("robots_disallowed", "/"), codes)
        self.assertNotIn(("robots_disallowed", "/docs/b.html"), codes)

        # Removing an Allow exception from an existing global block flags the newly blocked route.
        (self.before / "robots.txt").write_text(
            "User-agent: *\nDisallow: /\nAllow: /docs/\n", encoding="utf8"
        )
        robots.write_text("User-agent: *\nDisallow: /\n", encoding="utf8")
        result = compare(old, new)
        d.check(self.make_args(), result, old, new)
        codes = {(r["code"], r.get("target")) for r in result["regressions"]}
        self.assertNotIn(("robots_global_block", None), codes)
        self.assertIn(("robots_disallowed", "/docs/b.html"), codes)
        (self.before / "robots.txt").unlink()

        # Wildcard and end-anchor matching plus inline comments and CRLF.
        self.assertFalse(d._robots_disallowed([("disallow", "/docs/*.pdf$")], "/docs/report.pdf.html"))
        self.assertTrue(d._robots_disallowed([("disallow", "/docs/*.pdf$")], "/docs/a.pdf"))
        self.assertTrue(d._robots_disallowed([("disallow", "/docs/*.pdf$")], "/docs/sub/a.pdf"))
        self.assertFalse(d._robots_disallowed([("disallow", "/docs/*.pdf$")], "/docs/a.pdf/"))
        self.assertFalse(d._robots_disallowed([("disallow", "/$")], "/about/"))
        self.assertTrue(d._robots_disallowed([("disallow", "/$")], "/"))

        # Literal percent-encoded wildcard/anchor and normalized Unicode.
        robots.write_text(
            "User-agent: Googlebot\r\n"
            "Disallow: /%c3%bcr%c3%bcn/ # unicode comment\r\n"
            "Disallow: /a%2Ab\r\n"
            "Disallow: /end%24\r\n",
            encoding="utf8",
        )
        rules = d._robots_rules(self.after)
        self.assertTrue(d._robots_disallowed(rules, "/ürün/"))
        self.assertFalse(d._robots_disallowed(rules, "/axxxb"))
        self.assertTrue(d._robots_disallowed(rules, "/a%2ab"))
        self.assertFalse(d._robots_disallowed(rules, "/end"))
        self.assertTrue(d._robots_disallowed(rules, "/end%24"))

        # Pure global block emits only robots_global_block without per-route flood.
        robots.write_text("User-agent: *\nDisallow: /\n", encoding="utf8")
        result = compare(old, new)
        d.check(self.make_args(), result, old, new)
        self.assertEqual([r["code"] for r in result["regressions"]], ["robots_global_block"])

    def test_robots_unchanged_baseline_has_no_regression(self):
        pages = {"index.html": "<title>Home</title>", "private/a.html": "<title>A</title>"}
        old = self.write_pages(self.before, pages)
        new = self.write_pages(self.after, pages)
        for folder in (self.before, self.after):
            (folder / "robots.txt").write_text("User-agent: *\nDisallow: /private/\n", encoding="utf8")
        result = compare(old, new)
        d.check(self.make_args(), result, old, new)
        self.assertEqual(result["regressions"], [])

    def test_headers_unrelated_repeated_and_bot_scope(self):
        pages = {
            "index.html": "<title>Home</title>",
            "blog/post.html": "<title>Post</title>",
            "secret/page.html": "<title>Secret</title>",
        }
        old = self.write_pages(self.before, pages)
        new = self.write_pages(self.after, pages)
        headers = self.root / "_headers"
        deployment = self.root / "evidence.json"

        # Unrelated headers are ignored; repeated X-Robots-Tag rules are combined cumulatively.
        headers.write_text(
            "/*\n"
            "  X-Frame-Options: DENY\n"
            "  X-Content-Type-Options: nosniff\n"
            "  Cache-Control: public, max-age=300\n"
            "  Content-Security-Policy: default-src 'self'\n"
            "  X-Debug: X-Robots-Tag: noindex\n"
            "  X-Robots-Tag: bingbot: noindex, none\n"
            "  X-Robots-Tag: googlebot-news: noindex\n"
            "  X-Robots-Tag: googlebot-image: noindex\n"
            "  X-Robots-Tag: follow\n"
            "/blog/*\n"
            "  X-Robots-Tag: noindex\n"
            "  X-Robots-Tag: googlebot: index\n"
            "/secret/*\n"
            "  X-Robots-Tag: googlebot: follow noindex\n",
            encoding="utf8",
        )
        result = compare(old, new)
        d.check(self.make_args(headers=headers), result, old, new)
        self.assertEqual(
            {(r["code"], r.get("target")) for r in result["regressions"]},
            {
                ("header_noindex", "/blog/post.html"),
                ("header_noindex", "/secret/page.html"),
            },
        )

        # Combining deployment.json robots with _headers preserves earlier noindex.
        deployment.write_text(json.dumps({"/index.html": {"robots": "noindex"}}), encoding="utf8")
        headers.write_text("/*\n  X-Robots-Tag: index, follow\n", encoding="utf8")
        result = compare(old, new)
        d.check(self.make_args(deployment=deployment, headers=headers), result, old, new)
        self.assertEqual(
            [(r["code"], r.get("target")) for r in result["regressions"]],
            [("header_noindex", "/index.html")],
        )

        # Bot scoping and colon-valued directives in _header_noindex.
        for value, expected in [
            ("bingbot: noindex", False),
            ("bingbot: noindex, none", False),
            ("googlebot-news: noindex", False),
            ("googlebot-image: none", False),
            ("bingbot: max-snippet:0, noindex", False),
            ("bingbot: noindex\nindex, follow", False),
            ("googlebot: follow, bingbot: noindex", False),
            ("googlebot: noimageindex", False),
            ("noindex-test", False),
            ("googlebot: noindex", True),
            ("*: none", True),
            ("bingbot: noindex, googlebot: noindex", True),
            ("bingbot: noindex\nnoindex", True),
            ("noindex\ngooglebot: index", True),
            ("unavailable_after: 2026-01-01 00:00:00 UTC, noindex", True),
            ("max-snippet:0, noindex", True),
        ]:
            with self.subTest(value=value):
                self.assertEqual(d._header_noindex(value), expected)

        # Malformed _headers still raise ValueError.
        for bad in (
            "X-Robots-Tag: noindex\n",
            "/*\n  not a header\n",
            "/*\n  bad header: value\n",
            "//evil.example/\n  X-Robots-Tag: noindex\n",
        ):
            with self.subTest(bad=bad):
                headers.write_text(bad, encoding="utf8")
                with self.assertRaises(ValueError):
                    d.check(self.make_args(headers=headers), compare(old, new), old, new)

    def test_empty_render_and_failed_capture_are_incomplete_and_detected(self):
        pages = {"index.html": "<title>Home</title>"}
        old = self.write_pages(self.before, pages)
        new = self.write_pages(self.after, pages)
        deployment = self.root / "evidence.json"

        for bad_html in (
            "",
            "   \n\t  ",
            "<!-- capture failed -->",
            "<!-- truncated",
            "<!doctype html><html><head></head><body></body></html>",
            None,
        ):
            with self.subTest(bad_html=bad_html):
                deployment.write_text(
                    json.dumps({"/": {"status": 200, "html": bad_html}}),
                    encoding="utf8",
                )
                result = compare(old, new)
                d.check(self.make_args(deployment=deployment), result, old, new)
                self.assertEqual(result["evidence"], {"routes": 1, "status_observed": 1, "render_observed": 0})
                self.assertEqual(
                    [(r["code"], r.get("file"), r.get("target")) for r in result["regressions"]],
                    [("render_incomplete", "index.html", "/")],
                )

        # Parser failure during inspect_markup is also treated as incomplete.
        deployment.write_text(
            json.dumps({"/": {"status": 200, "html": "<title>Home</title>"}}),
            encoding="utf8",
        )
        with patch.object(d, "inspect_markup", side_effect=ValueError("bad markup")):
            result = compare(old, new)
            d.check(self.make_args(deployment=deployment), result, old, new)
        self.assertEqual(result["evidence"]["render_observed"], 0)
        self.assertIn("render_incomplete", {r["code"] for r in result["regressions"]})

        # Non-string, non-null html still fails validation.
        deployment.write_text(json.dumps({"/": {"status": 200, "html": 123}}), encoding="utf8")
        with self.assertRaises(ValueError):
            d.check(self.make_args(deployment=deployment), compare(old, new), old, new)

        # End-to-end gsc_ops.review + gsc_ops.evidence reports incomplete render_observed.
        deployment.write_text(json.dumps({"/": {"status": 200, "html": ""}}), encoding="utf8")
        rev = "c" * 40
        report = ops.review(
            {
                "before": str(self.before),
                "after": str(self.after),
                "base": BASE,
                "page": BASE,
                "commit": rev,
                "options": {"deployment": str(deployment)},
            }
        )
        summary = ops.evidence(report, rev, BASE)
        self.assertEqual(summary["incomplete"], ["render_observed"])
        self.assertIn("render_incomplete", summary["page_codes"])
        self.assertGreater(summary["blocking"], 0)

    def test_redirect_target_render_and_header_checks(self):
        target_html = (
            "<html><head><title>New</title>"
            f'<link rel="canonical" href="{BASE}new.html">'
            "</head><body><h1>New</h1></body></html>"
        )
        old = self.write_pages(
            self.before,
            {"old.html": "<title>Old</title>", "new.html": target_html},
        )
        new = self.write_pages(self.after, {"new.html": target_html})
        deployment = self.root / "evidence.json"

        cases = [
            (
                "render noindex",
                {
                    "status": 200,
                    "html": target_html.replace("</head>", '<meta name="robots" content="noindex"></head>'),
                },
                {"removed_page", "redirect_bad_target", "render_noindex"},
            ),
            (
                "render googlebot none",
                {
                    "status": 200,
                    "html": target_html.replace("</head>", '<meta name="googlebot" content="none"></head>'),
                },
                {"removed_page", "redirect_bad_target", "render_noindex"},
            ),
            (
                "render canonical differs",
                {
                    "status": 200,
                    "html": target_html.replace(f"{BASE}new.html", f"{BASE}other.html"),
                },
                {"removed_page", "redirect_bad_target", "render_canonical_differs"},
            ),
            (
                "render multiple canonicals",
                {
                    "status": 200,
                    "html": target_html.replace(
                        "</head>", f'<link rel="canonical" href="{BASE}new.html"></head>'
                    ),
                },
                {"removed_page", "redirect_bad_target"},
            ),
            (
                "render dropped canonical",
                {
                    "status": 200,
                    "html": "<html><head><title>New</title></head><body><h1>New</h1></body></html>",
                },
                {"removed_page", "redirect_bad_target", "render_resolved_canonical_mismatch"},
            ),
            (
                "render canonical outside head",
                {
                    "status": 200,
                    "html": (
                        "<html><head><title>New</title></head>"
                        f'<body><link rel="canonical" href="{BASE}new.html"><h1>New</h1></body></html>'
                    ),
                },
                {"removed_page", "redirect_bad_target"},
            ),
            (
                "header googlebot noindex",
                {"status": 200, "robots": "googlebot: noindex"},
                {"removed_page", "redirect_bad_target", "header_noindex"},
            ),
            (
                "header bingbot noindex allowed",
                {"status": 200, "robots": "bingbot: noindex"},
                set(),
            ),
            (
                "empty target render",
                {"status": 200, "html": ""},
                {"removed_page", "redirect_unverified", "render_incomplete"},
            ),
            (
                "404 target with empty render",
                {"status": 404, "html": ""},
                {"removed_page", "redirect_bad_target", "http_error", "render_incomplete"},
            ),
            (
                "clean target render",
                {"status": 200, "html": target_html},
                set(),
            ),
            (
                "status only backwards compatible",
                {"status": 200},
                set(),
            ),
        ]

        for label, dest_row, expected in cases:
            for status in (301, 308):
                with self.subTest(label=label, status=status):
                    deployment.write_text(
                        json.dumps({"/old.html": {"status": status, "location": "/new.html"}, "/new.html": dest_row}),
                        encoding="utf8",
                    )
                    result = compare(old, new)
                    d.check(self.make_args(deployment=deployment), result, old, new)
                    codes = {r["code"] for r in result["regressions"]}
                    if expected:
                        self.assertTrue(expected <= codes, f"{label}: expected {expected}, got {codes}")
                    else:
                        self.assertEqual(codes, set())
                    if "removed_page" in expected:
                        self.assertIn(
                            ("removed_page", "old.html"),
                            {(r["code"], r.get("file")) for r in result["regressions"]},
                        )
                    else:
                        self.assertNotIn("removed_page", codes)
