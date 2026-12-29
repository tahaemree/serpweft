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

def pulse_fixture(temp):
    from email.message import Message
    from unittest.mock import patch
    from gsc_live import pulse
    import os
    calls=[]
    def http(url,headers):
     calls.append(url)
     h=Message()
     h["Content-Type"]="application/pdf" if url.endswith("pdf") else "text/html"
     return (404,h,'') if url.endswith("robots.txt") else (200,h,'<title>Test</title>')
    with patch.dict(os.environ,SERPWEFT_PULSE_DB=str((Path(temp)/'p.db').resolve()),SERPWEFT_WATCH_HOSTS="example.org"),patch("time.sleep"),patch("gsc_live.request",http):
     p=dict(authorized=True,host="example.org",pages=[dict(url="https://example.org/"+s,indexable=True,canonical=None) for s in ("a.pdf","z")])

     return pulse(p, now=100), pulse(p, now=101)


class PulseTest(unittest.TestCase):
    def test_isolation(self):
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            first, second = pulse_fixture(temp)
            self.assertEqual(first["retries"][0]["due"], 1000)
            self.assertEqual(first["checked"][0]["url"], "https://example.org/z")
            self.assertEqual(second["requests"], 0)

class Quality(unittest.TestCase):
    def test_scope(self):
        from gsc_competition import provider_matrix
        p = example("provider-matrix")
        p["responses"][1]["target"] = "https://example.org/"
        self.assertEqual(len(provider_matrix(p)["series"]), 1)
        p["responses"][0]["as_of"] = "n/a"
        self.assertEqual(provider_matrix(p)["blocking"], 1)

    def test_uncertainty(self):
        from gsc_study import business_outcomes
        d = example("outcomes")
        self.assertEqual(business_outcomes(d)["metrics"]["key_events"]["status"], "zero_variance_warning")
        for field, value in (("crm", None), ("gsc", dict(data_state="all", overlap=True))):
            with self.assertRaises(ValueError):
                business_outcomes(dict(d, **{field: value}))

class Render(unittest.TestCase):
    def test_same_change(self):
        for field in ("robots", "resolved_canonical"):
            d = example("repair-check")
            row = d["after"]["devices"]["pages"][0]
            row["mobile_script"] = row["desktop_script"] = dict(changed_fields=[field])
            self.assertIn("required_devices", repair_check(d)["reasons"])

class Project(unittest.TestCase):
    def test_analysis(self):
        import tempfile
        from types import SimpleNamespace
        from gsc_workspace import analyze_project
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root/"dist").mkdir()
            (root/"package.json").write_text('{"dependencies":{"astro":"*"}}')
            (root/"dist/index.html").write_text("<title>Test</title>")
            (root/"dist/robots.txt").write_text("User-agent: *\nDisallow: /")
            (root/"stats").write_text('{"/":[20,5]}')
            args = SimpleNamespace(root=root, public=None, traffic=root/"stats", base="https://example.org")
            report = analyze_project(args)
            self.assertEqual(report["framework"], "astro")
            self.assertEqual(report["pages"][0]["lost_clicks"], 15)
            self.assertEqual(report["pages"][0]["findings"][-1]["code"], "robots_disallow")

class Tasks(unittest.TestCase):
    def test_authorized(self):
        from types import SimpleNamespace
        from gsc_workspace import review_tasks
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root/"app").mkdir()
            (root/"app/page.tsx").write_text("source")
            args = SimpleNamespace(root=root, allow_source=["app/page.tsx"], sources=None)
            page = dict(file="out/index.html", path="/", findings=[dict(code="noindex")])
            plan = review_tasks(args, dict(pages=[page, dict(page, path="/other")]))
            self.assertEqual(plan["unresolved"], ["/other"])
            self.assertEqual(plan["tasks"][0]["source"], "app/page.tsx")
