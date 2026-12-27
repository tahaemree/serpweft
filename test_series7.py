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
