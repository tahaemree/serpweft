import json
import os
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch


def example(name):
    return json.loads(Path("examples", name+".json").read_bytes())


class Joins(unittest.TestCase):
    def test_joint(self):
        from gsc_visibility import geo_track
        p=example('geo-track')
        p['market']=example('market-history')
        for b in p['market']['exports']:
         b.update(locale="tr-TR",device="mobile")
         b['keywords'][1]['url']='https://example.net/'
        p.update(timezone="UTC",organic_leads=dict(domain="example.org",timezone="UTC",authorized=True,channel="Organic Search",rows=[dict(date=p['dates'][0],page="https://example.org/",qualified_leads=1)]))

        result = geo_track(p)
        self.assertTrue(result["market"]["rows"])
        self.assertTrue(any(not row["own"] for row in result["market"]["rows"]))

class Coverage(unittest.TestCase):
    def test_stale(self):
        from gsc_competition import market_inbox
        with tempfile.TemporaryDirectory() as d:
            r = market_inbox(example("market-history"), Path(d), "2026-01-03")
            self.assertEqual(r["opportunities"], [])

    def test_empty(self):
        from gsc_study import follow_up
        p = example("follow-up")
        p["observations"][0]["pages"] = {}
        self.assertEqual(follow_up(p)["timeline"][1]["status"], "insufficient")
