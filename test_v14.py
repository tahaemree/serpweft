import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


def example(name):
    return json.loads(Path("examples", name+".json").read_bytes())


class Repair(unittest.TestCase):
    def test_replacement(self):
        from gsc_workspace import repair_check
        d = example("repair-check")
        row = d["before"]["review"]["regressions"][0]
        for name, links in (("before", ["/a", "/b"]), ("after", ["/c"])):
            review = d[name]["review"]
            review["regressions"] = [dict(row, level="warning", code="broken_internal_link", target=u) for u in links]
            review["blocking"] = 0
        check = repair_check(d)
        self.assertIn("new_regression", check["reasons"])
        self.assertEqual(len(check["introduced"]), 1)
        self.assertEqual(check["next_step"], "stop")

    def test_missing(self):
        from gsc_workspace import review_tasks
        args = SimpleNamespace(root=Path.cwd(), sources=None, allow_source=[])
        plan = review_tasks(args, dict(pages=[], skipped=1))
        self.assertEqual(plan["next_step"], "review_scope")
