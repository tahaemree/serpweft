import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest


class InventoryIntegrity(unittest.TestCase):
    def test_hole_and_same_size_edit(self):
        from gsc_evidence import inventory
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/"dist"
            root.mkdir()
            for name in "abc":
                (root/f"{name}.html").write_bytes(b"<title>A</title>")
            config = dict(root=root,state=root.parent/"db",base="https://example.org/",commit="a"*40)
            self.assertTrue(inventory(config)["complete"])
            db = sqlite3.connect(config["state"])
            with db:
                db.execute("DELETE FROM inventory_pages WHERE url LIKE '%/b.html'")
            db.close()
            result = inventory(config)
            self.assertEqual([e["summary"]["page_url"] for e in result["batch"]],["https://example.org/b.html"])
            file = root/"a.html"
            stat = file.stat()
            file.write_bytes(b"<title>B</title>")
            os.utime(file,ns=(stat.st_atime_ns,stat.st_mtime_ns))
            with self.assertRaises(ValueError):
                inventory(config)

class Screens(unittest.TestCase):
    def test_multilingual(self):
        from gsc_live import observe
        from email.message import Message
        def check(title):
            body=f'<title>{title}</title><meta name="robots" content="noindex"><form></form>'
            return observe(dict(url="https://example.org/",indexable=True,canonical=None),
                           fetch=lambda u:(200,Message(),body))
        for title in ("Please verify you are a human","Verify you are human","Erişim engellendi",
                      "ERİŞİM ENGELLENDİ","Accès refusé","Giriş yap"):
            self.assertIn("unobserved",check(title))
        for title in ("Access denied errors in Python","How to log in","Erişim engellendi hatası"):
            self.assertEqual(check(title),["index_intent"])
