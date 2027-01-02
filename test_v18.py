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
