import json
import unittest
from pathlib import Path

from gsc_workspace import repair_check


def example(name):
    return json.loads(Path(f"examples/{name}.json").read_text(encoding="utf8"))


class ReleaseTests(unittest.TestCase):
    def test_shared(self):
        for n in (2, 51, 1000):
            d = example("repair-check")
            for obj in (d["before"], d["after"]):
                obj["max_pages"] = 1
                for i in range(1, n):
                    obj["routes"]["by_url"][f"https://example.org/guides/{i}/"] = "src/test.tsx"
                    obj["routes"]["sources"][f"guides/{i}/index.html"] = "src/test.tsx"
                obj["review"].update(after_pages=n, evidence=dict(routes=n, status_observed=n, render_observed=n))
            proof = d["after"]["devices"]
            rows = [dict(proof["pages"][0], path=f"/guides/{i}/") for i in range(1, n)]
            proof["batches"] = [dict(commit=proof["commit"], pages=rows)]
            self.assertEqual(repair_check(d)["reasons"], [])
            rows.pop()
            self.assertTrue(repair_check(d)["blocking"])
            rows.append(proof["pages"][0])
            with self.assertRaises(ValueError):
                repair_check(d)
