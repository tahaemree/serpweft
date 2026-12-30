import json
import os
import tempfile
import unittest
from datetime import UTC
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
