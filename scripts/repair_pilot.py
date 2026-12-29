"""Exercise route ownership on simulated exports, without running framework builds."""
from pathlib import Path
from types import SimpleNamespace
import json
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from gsc_workspace import analyze_project, review_tasks, compare_plans


def trial(framework, name, i):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        file = root/name
        file.parent.mkdir(parents=True,exist_ok=True)
        (root/"dist").mkdir()
        (root/"package.json").write_text(json.dumps({"dependencies":{framework:"*"}}))
        (root/"routes.json").write_text(json.dumps({"/":name}))
        args = SimpleNamespace(root=root,public=Path("dist"),base="https://example.org",
            allow_source=[name],sources=root/"routes.json" if framework=="react" else None,traffic=None)
        def plan(marker,extra=""):
            file.write_text(marker or "index")
            (root/"dist/index.html").write_text(
                f'<html><head><title>Example {i}</title>{marker}</head><body><h1>Item {i}</h1>{extra}</body></html>')
            return review_tasks(args,analyze_project(args))
        old = plan('<meta name="robots" content="noindex">' if i%2 else '<meta http-equiv="refresh" content="0;url=/other/">')
        fixed = plan("")
        bad = plan("",'<a href="/gone">Item</a>')
        if not old["tasks"] or old["tasks"][0]["source"]!=name:
            raise AssertionError("Missing owner")
        if compare_plans(old,fixed)["reasons"] or "introduced" not in compare_plans(old,bad)["reasons"]:
            raise AssertionError("Unexpected decision")


if __name__=="__main__":
    cases = {"next":"app/(shop)/(web)/page.tsx","astro":"src/pages/index.astro",
             "nuxt":"pages/index.vue","laravel":"resources/views/index.blade.php","react":"src/App.tsx"}
    for framework,name in cases.items():
        for i in range(20):
            trial(framework,name,i)
    print(json.dumps(dict(simulated=True,layouts=list(cases),positive=100,negative=100)))
