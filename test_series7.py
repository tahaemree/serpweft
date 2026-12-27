import unittest
from test_v600 import clean_base
from gsc_workspace import workspace


class Evidence(unittest.TestCase):
    def test_required(self):
        data = clean_base()
        data["required_evidence"] = ["routes","traffic"]
        self.assertIn("required_routes",workspace(data)["publish"]["blockers"])
        data["review"]["evidence"]["render_observed"] = -1
        with self.assertRaises(ValueError):
            workspace(data)

    def test_unmapped(self):
        data = clean_base()
        row = dict(file="other.html",code="noindex",level="warning")
        data["review"]["regressions"] = [row]
        self.assertEqual(workspace(data)["unmapped"],[row])
        row["level"]="bogus"
        with self.assertRaises(ValueError):
            workspace(data)

class Indexing(unittest.TestCase):
    def test_refresh_and_dates(self):
        from gsc_page import inspect_markup,expiration
        for seconds,code in [(0,'instant'),(4,'review')]:
            result,_=inspect_markup('https://example.org/',f'<meta http-equiv=Refresh content="{seconds};url=/next">')
            self.assertIn('meta_refresh_'+code,[x['code'] for x in result['findings']])
        self.assertEqual(expiration('unavailable_after: 1 Jan 2020 00:00:00 GMT'),'unavailable_after_expired')
        self.assertIsNone(expiration('unavailable_after: 2099-01-01'))
        self.assertEqual(expiration('unavailable_after: invalid'),'unavailable_after_invalid')

class Impact(unittest.TestCase):
    def test_change(self):
        from test_v600 import FIXTURE
        import json
        data=json.loads(FIXTURE.read_text())
        data["changed_files"]=["src/guides/template.tsx"]*2+["other.tsx"]
        summary=workspace(data)["change_impact"]
        self.assertEqual(summary["unmapped_files"],["other.tsx"])
        self.assertGreaterEqual(summary["matched_clicks"],120)
        self.assertEqual(summary["affected_pages"],len(set(summary["sample"])))
        data["changed_files"]=["../outside"]
        with self.assertRaises(ValueError):
            workspace(data)
