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
