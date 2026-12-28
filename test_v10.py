import unittest
from email.message import Message

from gsc_live import observe


class ResponseIdentity(unittest.TestCase):
    def test_blocked(self):
        row = dict(url="https://example.org/", indexable=True, canonical=None)
        def probe(title):
            return observe(row, fetch=lambda _: (200, Message(),
                f'<title>{title}</title><meta name="robots" content="noindex">'))
        for title in ("Unsupported client – Canva", "Your request has been blocked. Try again"):
            self.assertEqual(probe(title), ["unobserved", "suspected_interstitial"])
        self.assertEqual(probe("How to build a captcha"), ["index_intent"])
        row["required_text"] = "Products"
        self.assertIn("unobserved", probe("Login"))
        self.assertEqual(probe("PRODUCTS"), ["index_intent"])
