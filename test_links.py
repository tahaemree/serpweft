import tempfile
import unittest
from pathlib import Path
from scripts.link_review import compare_links


class Links(unittest.TestCase):
    def test_fragment_and_loss(self):
        with tempfile.TemporaryDirectory() as temp:
            before, after = Path(temp)/"old", Path(temp)/"new"
            base = "https://example.org/"
            url = base + "a.html"
            for folder in (before, after):
                folder.mkdir()
                (folder/"index.html").write_text('<a href="a.html#%C3%BC">A</a><a href="a.html#old">old</a>')
                (folder/"a.html").write_text('<div id="ü"></div>' if folder == before else "",encoding="utf8")
                (folder/"b.html").write_text('<a href="a.html">A</a>' if folder == before else "")
            info = compare_links(before,after,base)
            self.assertEqual(info["lost_inlinks"][url], [2,1])
            self.assertFalse(info["new_missing_fragments"])
            result = compare_links(before,after,base,fragments=True,minimum={url:2})
            self.assertEqual(result["below_minimum"],[url])
            self.assertEqual(result["new_missing_fragments"],[("index.html",url,"ü")])
