import unittest
from unittest.mock import patch
from email.message import Message
from datetime import datetime, timezone, timedelta
from gsc_live import observe, watch

URL = "https://example.org/"


class Live(unittest.TestCase):
    def test_headers(self):
        for value in [
            '</json>; rel="alternate"; type="application/json"',
            "</en>; rel=alternate; hreflang=en",
            '</>; rel="nofollow canonical"',
        ]:
            headers = Message()
            headers["Link"] = value
            with patch(
                "gsc_live.request",
                return_value=(200, headers, "<link rel=canonical href=/>"),
            ):
                self.assertEqual(
                    observe(
                        dict(url=URL, indexable=True, canonical="https://EXAMPLE.ORG/")
                    ),
                    [],
                )

    def test_unavailable(self):
        now = datetime.now(timezone.utc)
        data = dict(
            commit="a" * 40,
            published_at=now.isoformat(),
            budget=1,
            pages=[dict(url=URL, indexable=True, canonical=None)],
        )
        with (
            patch.dict("os.environ", SERPWEFT_WATCH_HOSTS="example.org"),
            patch("gsc_live.observe", side_effect=[["title"], ["http_404"]]),
        ):
            data["previous"] = watch(data, now + timedelta(minutes=15))
            self.assertFalse(watch(data, now + timedelta(days=1))["resolved"])


class Bundle(unittest.TestCase):
    def test_decisions(self):
        import tempfile, json
        from pathlib import Path
        from test_v600 import clean_base
        from gsc_release import prepare, verify, strict_json

        for decision in ("hold", "reject"):
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "review"
                prepare(
                    dict(workspace=dict(clean_base(), publish=dict(decision=decision))),
                    path,
                )
                agent = json.loads((path / "agent.json").read_bytes())
                self.assertEqual(agent["next_step"], "stop")
                self.assertEqual(agent["allowed_actions"], ["inspect"])
                digest = verify(path)["manifest_sha256"]
                with patch.dict("os.environ", SERPWEFT_MANIFEST_SHA256=digest):
                    self.assertTrue(verify(path)["pinned"])
                with patch.dict("os.environ", SERPWEFT_MANIFEST_SHA256="0" * 64):
                    with self.assertRaises(ValueError):
                        verify(path)
        for raw in ('{"a":1,"a":2}', "[NaN]"):
            with self.assertRaises(ValueError):
                strict_json(raw)

class Incremental(unittest.TestCase):
    def test_no_read(self):
        from gsc_verify import ParseCache,scan
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            page=root/"index.html"
            page.write_text("<title>Example</title>")
            cache=ParseCache(root/"cache",True)
            first=scan(root,URL,cache=cache)
            cache.save()
            second=ParseCache(root/"cache",True)
            with patch.object(Path,"read_bytes",side_effect=AssertionError):
                self.assertEqual(scan(root,URL,cache=second),first)
            page.write_text("<meta name=robots content=noindex>")
            self.assertIn("noindex",scan(root,URL,cache=second)["index.html"])
