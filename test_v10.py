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

class HeadScope(unittest.TestCase):
    def test_implicit(self):
        from gsc_page import inspect_markup
        link = '<link rel="canonical" href="/">'
        for prefix, expected in [("<div>", 0), ("text", 0), ("<title>OK</title>", 1),
                                 ("<template><div></div></template>", 1),
                                 ("<noscript><img></noscript>", 1)]:
            report, _ = inspect_markup("https://example.org/", "<head>"+prefix+link)
            self.assertEqual(report["counts"]["canonical"], expected)
            self.assertEqual(any(x["code"]=="canonical_noscript_review"
                                 for x in report["findings"]), "noscript" in prefix)

class LargePage(unittest.TestCase):
    def test_bound_summary(self):
        from gsc_evidence import page_summary, unpack
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as folder:
            path = Path(folder)/"index.html"
            path.write_text("<title>Private</title>" + "x"*500001)
            url = "https://example.org/"
            data = page_summary(dict(page_url=url,path=path))
            self.assertNotIn("Private", str(data))
            self.assertEqual(unpack(data["summary"],data["summary_sha256"],url)["counts"]["titles"],1)
            with self.assertRaises(ValueError):
                unpack(data["summary"],data["summary_sha256"],url+"x")
            data["summary"]["counts"]["titles"]=0
            with self.assertRaises(ValueError):
                unpack(data["summary"],data["summary_sha256"],url)
