"""Prepare a private, reviewable release folder. No publishing or network calls."""

import hashlib
import os
import json
from pathlib import Path
import tempfile

from gsc_dashboard import dashboard
from gsc_workspace import workspace, _check_page


PRODUCER = "18.0.0"


def strict_json(raw):
    def unique(items):
        result = dict(items)
        if len(result) != len(items):
            raise ValueError("Repeated JSON field")
        return result

    def reject(value):
        raise ValueError("Non-finite JSON number")

    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject)


def prepare(data, destination):
    from gsc_ops import review

    if destination.exists() or destination.is_symlink():
        raise ValueError("Choose an unused output folder")
    source = dict(data["workspace"])
    if "build" in data:
        if "review" in source:
            raise ValueError("Choose one review source")
        build = data["build"]
        if set(build) - {"before", "after", "base", "options", "entrypoints"}:
            raise ValueError("Unknown build option")
        _check_page(source["site_url"], build["base"])
        source["review"] = review(
            dict(build, commit=source["commit"], page=source["page"])
        )
    plan = workspace(source)
    panels = {
        key: data[key]
        for key in (
            "analysis",
            "operations",
            "trend",
            "graph",
            "keywords",
            "competition",
            "visibility",
        )
        if key in data
    }
    details = dashboard({**panels, "workspace": source})

    def encode(value):
        return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"

    impact = plan["change_impact"]
    blockers = len(plan["blockers"])
    checks = "\n".join("- " + s for s in plan["verification"]["checks"])
    rollback = "\n".join("- " + s for s in plan["rollback"]["steps"])
    findings = source["review"]["regressions"]
    changes = []
    for item in findings[:20]:
        code = item["code"]
        if not code.isascii() or not code.replace("_","").isalnum():
            code = "review"
        values = [v if type(v) is int else "unknown" for v in (item.get("before"),item.get("after"))]
        changes.append(f"| `{code}` | {values[0]} | {values[1]} |")
    comparison = "\n".join(changes) or "| No reported regression | — | — |"
    observed = sum(bool(t["devices"] and t["devices"]["complete"]) for t in plan["tasks"])
    summary = f"""# SerpWeft release review

Revision `{plan["commit"]}`

**{plan["risk"].upper()}** · {blockers} blockers · {len(plan["evidence_gaps"])} evidence gaps

Changed-file mapping covers {impact["affected_pages"]} pages. {len(impact["unmapped_files"])} changed files lack a route. Check private reports for traffic and scoped source details.

## Repair priority

{len(changes)} of {len(findings)} regressions shown. Device evidence covers {observed} of {len(plan["tasks"])} listed tasks. Check source locations and shared pages in the private Repairs panel. Compare an unchanged sibling after every template edit.

| Finding | Before | After |
| --- | ---: | ---: |
{comparison}

## Verification

{checks}

## Rollback

{rollback}

Human review required. This bundle never publishes a change.
"""
    decision = plan["agent_decision"]
    handoff = dict(
        publish=plan["publish"],
        change_impact=impact,
        unmapped=plan["unmapped"],
        decision_reason=plan["publish"]["note"],
        required_approval=True,
        **decision,
        content_advice=plan["content_advice"],
        schema="serpweft-agent/3",
        commit=plan["commit"],
        client=plan["client"],
        property=plan["site_url"],
        blockers=plan["blockers"],
        gaps=plan["evidence_gaps"],
        changes=plan["simulation"],
        tasks=plan["tasks"],
        remaining=plan["total_candidates"] - len(plan["tasks"]),
        verification=plan["verification"],
        evidence_status=plan["evidence_status"],
        rollback=plan["rollback"],
    )
    payloads = {
        "agent.json": encode(handoff),
        "panels.json": encode(panels),
        "workspace.json": encode(source),
        "plan.json": encode(plan),
        "review.md": summary,
        "report.html": details,
    }
    files = {k: hashlib.sha256(v.encode()).hexdigest() for k, v in payloads.items()}
    manifest = dict(
        schema="serpweft-release/4",
        producer=PRODUCER,
        commit=source["commit"],
        review_sha256=plan["verification"]["review_sha256"],
        files=files,
        blocking=blockers,
        decision=decision["effective"],
        auto_publish=False,
    )
    payloads["manifest.json"] = encode(manifest)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        folder = Path(staging) / "bundle"
        folder.mkdir(mode=0o700)
        for name, value in payloads.items():
            (folder / name).write_bytes(value.encode())
        if destination.exists() or destination.is_symlink():
            raise ValueError("Output exists")
        folder.rename(destination)
    return manifest


def _seal(root):
    files = ("repair.json", "candidate/manifest.json", "before.json", "allowed.json")
    return hashlib.sha256(b"".join(hashlib.sha256((root/name).read_bytes()).digest()
                                   for name in files)).hexdigest()


def verify(folder):
    root = Path(folder)
    if (root / "candidate").is_dir():
        if (root.is_symlink() or any(p.is_symlink() for p in root.iterdir())
                or {p.name for p in root.iterdir()} != {"candidate","repair.json","before.json","allowed.json","seal"}):
            raise ValueError("Unexpected handoff artifacts")
        if (root/"candidate/manifest.json").is_symlink():
            raise ValueError("Invalid candidate manifest")
        seal = _seal(root)
        pin = os.getenv("SERPWEFT_HANDOFF_SHA256")
        signature = os.getenv("SERPWEFT_HANDOFF_SIGNATURE")
        if signature is not None:
            from cryptography.exceptions import InvalidSignature
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
            try:
                Ed25519PublicKey.from_public_bytes(bytes.fromhex(os.environ["SERPWEFT_VERIFY_KEY"])).verify(
                    bytes.fromhex(signature), bytes.fromhex(seal))
            except (InvalidSignature, KeyError) as exc:
                raise ValueError("Invalid handoff signature") from exc
        if os.getenv("SERPWEFT_STRICT_CI") == "1" and not (signature or pin):
            raise ValueError("Pin the whole handoff independently")
        if seal != (root/"seal").read_text() or seal != os.getenv("SERPWEFT_HANDOFF_SHA256", seal).lower():
            raise ValueError("Repair evidence changed")
        verified = verify(root/"candidate")
        result = strict_json((root/"repair.json").read_bytes())
        if result["candidate_manifest_sha256"] != verified["manifest_sha256"] or result["commit"] != verified["commit"]:
            raise ValueError("Candidate mismatch")
        from gsc_workspace import repair_check
        before = strict_json((root/"before.json").read_bytes())
        after = strict_json((root/"candidate/workspace.json").read_bytes())
        allowed = strict_json((root/"allowed.json").read_bytes())
        expected = repair_check(dict(before=before, after=after, baseline=result["baseline"], authorized_sources=allowed))
        if verified["blocking"] or verified["decision"] in ("hold", "rejected"):
            expected.update(next_step="stop", blocking=max(1, expected["blocking"]))
        if (result["before_commit"] != before["commit"] or result["changed_files"] != after["changed_files"]
                or result["repair_changed_files"] != after["changed_files"]
                or result["before_review_sha256"] != workspace(before)["review"]["review_sha256"]
                or any(result[k] != json.loads(json.dumps(v)) for k, v in expected.items())):
            raise ValueError("Inconsistent handoff")
        return dict(verified, handoff_sha256=seal, handoff_signed=bool(signature), handoff_pinned=bool(pin),
                    blocking=result["blocking"], next_step=result["next_step"])
    path = Path(folder)
    expected = {
        "agent.json",
        "panels.json",
        "workspace.json",
        "plan.json",
        "report.html",
        "review.md",
    }
    entries = list(path.iterdir()) if not path.is_symlink() else []
    if path.is_symlink() or {p.name for p in entries} != expected | {"manifest.json"}:
        raise ValueError("Unexpected folder")
    if any(p.is_symlink() or not p.is_file() for p in entries):
        raise ValueError("Unexpected artifact")
    raw = (path / "manifest.json").read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    public = os.getenv("SERPWEFT_VERIFY_KEY")
    signature = os.getenv("SERPWEFT_SIGNATURE")
    if public is not None or signature is not None:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        if not public or not signature:
            raise ValueError("Both key and signature required")
        try:
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(public)).verify(bytes.fromhex(signature), raw)
        except InvalidSignature as exc:
            raise ValueError("Invalid manifest signature") from exc
    pin = os.getenv("SERPWEFT_MANIFEST_SHA256")
    if pin is not None and digest != pin.lower():
        raise ValueError("Unexpected manifest digest")
    manifest = strict_json(raw)
    expected_commit = os.getenv("SERPWEFT_EXPECT_COMMIT")
    strict = os.getenv("SERPWEFT_STRICT_CI", "0")
    if strict not in ("0", "1") or (strict == "1" and (not expected_commit or not (pin or public))):
        raise ValueError("Strict verification requires commit and independently trusted proof")
    if expected_commit is not None and expected_commit != manifest["commit"]:
        raise ValueError("Wrong build revision")
    if manifest.get("producer") != PRODUCER:
        raise ValueError("Use the producing SerpWeft version")
    if manifest["schema"] != "serpweft-release/4" or set(manifest["files"]) != expected:
        raise ValueError("Invalid manifest")
    for name in expected:
        if (
            hashlib.sha256((path / name).read_bytes()).hexdigest()
            != manifest["files"][name]
        ):
            raise ValueError("Changed artifact")
    panels = strict_json((path / "panels.json").read_bytes())
    source = strict_json((path / "workspace.json").read_bytes())
    if not isinstance(panels, dict) or set(panels) - {
        "analysis",
        "operations",
        "trend",
        "graph",
        "keywords",
        "competition",
        "visibility",
    }:
        raise ValueError("Unknown panel input")
    with tempfile.TemporaryDirectory() as tmp:
        regenerated = prepare(dict(panels, workspace=source), Path(tmp) / "check")
        if regenerated != manifest:
            raise ValueError("Inconsistent manifest or output")
    return dict(
        verified=True,
        producer=PRODUCER,
        manifest_sha256=digest,
        pinned=pin is not None,
        signed=public is not None,
        commit=manifest["commit"],
        blocking=manifest["blocking"],
        decision=manifest["decision"],
        auto_publish=False,
    )

def handoff(data, allowed, destination):
    """Recompute repair scope from the checked-out repository, without running a build."""
    import subprocess
    from gsc_workspace import COMMIT_RE, _check_path, repair_check

    before, after = data["before"], dict(data["after"])
    revisions = [data["baseline"], before["commit"], after["commit"]]
    if not all(COMMIT_RE.fullmatch(sha) for sha in revisions) or len(set(revisions)) != 3:
        raise ValueError("Expected three distinct full Git revisions")
    for name in allowed:
        _check_path(name)
    if destination.exists() or destination.is_symlink():
        raise ValueError("Use a new output directory")

    def git(*args):
        try:
            return subprocess.check_output(["git", "--no-replace-objects", *args], stderr=subprocess.DEVNULL,
                                           timeout=60).decode("utf8")
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            raise ValueError("Unable to verify the local Git history") from exc

    if git("rev-parse", "HEAD").strip() != revisions[2]:
        raise ValueError("Check out the reviewed candidate")
    for start, end in zip(revisions, revisions[1:]):
        git("merge-base", "--is-ancestor", start, end)
    names = git("diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", *revisions[1:], "--")
    after["changed_files"] = sorted(k for k in names.split(chr(0)) if k)
    after["required_evidence"] = sorted(set(after.get("required_evidence", [])) | {"devices","routes"})
    result = repair_check(dict(data, after=after, authorized_sources=allowed))
    result["changed_files"] = after["changed_files"]
    result["repair_changed_files"] = after["changed_files"]
    result["cumulative_changed_files"] = sorted(filter(None, git(
        "diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", revisions[0], revisions[2], "--").split(chr(0))))
    result["before_commit"] = revisions[1]
    result["producer"] = PRODUCER
    result["before_review_sha256"] = workspace(before)["review"]["review_sha256"]
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        root = Path(temp)/"handoff"
        root.mkdir(mode=0o700)
        manifest = prepare(dict(workspace=after), root/"candidate")
        result["candidate_manifest_sha256"] = hashlib.sha256((root/"candidate/manifest.json").read_bytes()).hexdigest()
        if manifest["blocking"] or manifest["decision"] in ("hold","rejected"):
            result["next_step"] = "stop"
            result["blocking"] = max(1,result["blocking"])
        (root/"repair.json").write_text(json.dumps(result, indent=2, allow_nan=False),encoding="utf8")
        if destination.exists() or destination.is_symlink():
            raise ValueError("Output exists")
        for name, value in (("before", before), ("allowed", allowed)):
            (root/(name+".json")).write_text(json.dumps(value, allow_nan=False), encoding="utf8")
        result["handoff_sha256"] = _seal(root)
        (root/"seal").write_text(result["handoff_sha256"])
        root.rename(destination)
    return result

def _verify_copy(work, verifier, image):
    import subprocess
    import sys
    import uuid
    import re
    command = [sys.executable, "-I", str(verifier)]
    name = "serpweft-" + uuid.uuid4().hex
    if image is not None:
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", image) or any(
            c in str(p) for p in (work, verifier) for c in (",", '"', "\n", "\r")
        ):
            raise ValueError("Use an immutable local image ID and plain paths")
        uid = getattr(os, "getuid", lambda: 65532)() or 65532
        gid = getattr(os, "getgid", lambda: 65532)() or 65532
        command = [
            "docker", "run", "--rm", "--pull=never", "--name", name,
            "--network=none", "--read-only", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--memory=1g", "--cpus=2",
            "--pids-limit=128", "--user", f"{uid}:{gid}",
            "--tmpfs", "/tmp:rw,nosuid,nodev,size=128m",
            "--mount", f"type=bind,src={work},dst=/work",
            "--mount", f"type=bind,src={verifier},dst=/check.py,readonly",
            "--workdir", "/work", "--entrypoint", "python", image, "-I", "/check.py"
        ]
    streams = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        status = subprocess.run(command, cwd=work, timeout=600, **streams).returncode
    except subprocess.TimeoutExpired:
        if image is not None:
            subprocess.run(["docker", "rm", "-f", name], timeout=30, **streams)
        return dict(image=image, exit_code=None, diagnostic="verifier_timeout")
    return dict(image=image, exit_code=status, diagnostic=None if status==0 else "verifier_failed")


def rehearse(root, plan, raw, allowed, approval, verifier, *, recheck=False, sources=None, traffic=None, collect=None, image=None):
    """Exercise reviewed changes with an operator-supplied check outside the project."""
    import subprocess
    import shutil
    from gsc_workspace import _check_path

    root = root.resolve(strict=True)
    verifier = verifier.resolve(strict=True)
    if (not verifier.is_file() or verifier.is_relative_to(root) or verifier.suffix != ".py"
            or len(raw)>8_000_000 or hashlib.sha256(raw).hexdigest() != approval):
        raise ValueError("Check candidate approval and trusted external verifier")
    changes = strict_json(raw)
    if recheck:
        from gsc_workspace import _source_map
        scope = plan["scope"]
        mapping, manifest, framework, _, shared = _source_map(sources,scope)
        if (hashlib.sha256(json.dumps(mapping,sort_keys=True).encode()).hexdigest()!=scope["mapping"]
                or manifest!=scope["manifest"] or framework!=scope["framework"]
                or shared!=plan["shared_templates"]):
            raise ValueError("Check source mapping before rehearsal")
    planned = {t["source"] for t in plan["tasks"]}
    if (not isinstance(changes,dict) or not changes or not set(changes) <= planned.intersection(allowed)
            or plan["skipped"] or plan["unresolved"] or plan["next_step"]!="human_review"):
        raise ValueError("Incomplete or unauthorized plan")
    def git(*args):
        try:
            return subprocess.check_output(["git","--no-replace-objects",*args],cwd=root,
                                           stderr=subprocess.DEVNULL,timeout=60).decode()
        except subprocess.SubprocessError as exc:
            raise ValueError("Unable to verify Git checkout") from exc
    if git("rev-parse","--show-prefix").strip() or git("status","--porcelain","--untracked-files=no"):
        raise ValueError("Use a clean repository root")
    head = git("rev-parse","HEAD").strip()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        # Copy only ordinary tracked files. Never follow submodules or links.
        for entry in git("ls-files","--stage","-z").split(chr(0)):
            if not entry:
                continue
            mode,name = entry.split(chr(9),1)
            _check_path(name)
            source = root/name
            if (mode.split()[0] not in ("100644","100755") or source.resolve()!=source
                    or not source.is_file() or ".git" in name.lower().split("/")):
                raise ValueError("Use regular tracked files only")
            target = work/name
            target.parent.mkdir(exist_ok=True,parents=True)
            shutil.copy(source,target)
        hashes = {}
        for name,text in changes.items():
            _check_path(name)
            path = work/name
            if (not isinstance(text,str) or not path.is_file() or path.resolve()!=path
                    or hashlib.sha256(path.read_bytes()).hexdigest()!=plan["sources"][name]):
                raise ValueError("Changed baseline or invalid source")
            raw_text = text.encode()
            hashes[name] = hashlib.sha256(raw_text).hexdigest()
            if hashes[name] == plan["sources"][name]:
                raise ValueError("Empty change")
            path.write_bytes(raw_text)
        verification = _verify_copy(work, verifier, image)
        diagnostic = verification["diagnostic"]
        ok = diagnostic is None
        comparison = None
        if ok and recheck:
            from types import SimpleNamespace
            from gsc_workspace import analyze_project, review_tasks, compare_plans
            scope = plan["scope"]
            args = SimpleNamespace(root=work,base=scope["origin"],public=scope["build"],
                url_style=scope["url_style"],slash_aliases=scope["aliases"],robots_agent=scope["robots_agent"],
                allow_source=list(plan["sources"]),sources=sources,traffic=traffic)
            after = review_tasks(args,analyze_project(args))
            if collect is not None:
                collect.update(after)
            comparison = compare_plans(plan,after)
            ok = not comparison["reasons"] and set(comparison["changed"]) == set(changes)
            if not ok:
                diagnostic = "evidence_regression"
        ok = ok and all((work/k).is_file() and (work/k).resolve()==work/k
                        and hashlib.sha256((work/k).read_bytes()).hexdigest()==v for k,v in hashes.items())
    draft = None
    if ok and comparison:
        draft = (f"## SEO change review\nBaseline `{head}`, candidate `{approval}`.\n"
                 f"Cleared {len(comparison['cleared'])} findings across {len(changes)} files.\n"
                 "- [ ] Check desktop and mobile evidence\n- [ ] Verify Git diff and rollback\n"
                 "- [ ] Register post-deployment measurements")
    return dict(head=head, verification=verification, candidate_sha256=approval, changes=hashes, blocking=int(not ok),
                review_draft=draft, comparison=comparison, diagnostic=None if ok else diagnostic or "source_drift",
                next_step="verify_devices_and_git" if ok else "stop", auto_publish=False)

def autopilot(args):
    """Prepare local evidence. Never infer permission from project contents."""
    from gsc_workspace import analyze_project, review_tasks
    from gsc_dashboard import project_report

    output = args.output.absolute()
    root = args.root.resolve(strict=True)
    if (
        output.exists()
        or output.is_symlink()
        or output.resolve().is_relative_to(root)
        or not output.parent.is_dir()
    ):
        raise ValueError("Choose a fresh private sibling folder")
    if getattr(args, "check_image", None) is not None and not args.candidate:
        raise ValueError("Container needs an approved candidate")
    options = [args.candidate, args.trusted_check, args.approve_sha256]
    if any(options) and (not all(options) or args.edits):
        raise ValueError("Separate drafting from approval")
    documents = [] if getattr(args, "studio", False) or getattr(args, "signals", None) else None
    audit = analyze_project(args, intent_pages=documents)
    plan = review_tasks(args, audit)
    tasks = sorted(plan["tasks"], key=lambda row: (row["priority"], row["source"]))
    for task in tasks:
        traffic = [plan["graph"][r]["clicks"] for r in task["routes"]]
        task["known_clicks"] = sum(n for n in traffic if n is not None)
        task["unknown_routes"] = traffic.count(None)
    plan["tasks"] = sorted(
        tasks, key=lambda row: (row["priority"], -row["known_clicks"])
    )
    result = dict(
        tasks=len(tasks),
        blocking=int(plan["next_step"] != "human_review"),
        next_step=plan["next_step"],
        auto_publish=False,
    )

    def encode(obj):
        return json.dumps(obj, sort_keys=True, indent=2, allow_nan=False).encode()

    files = {"plan.json": encode(plan), "audit.html": project_report(audit).encode()}
    if documents is not None:
        from gsc_evidence import intent_audit
        from gsc_dashboard import review_center
        signals = {}
        source = getattr(args, "signals", None)
        if source:
            if source.stat().st_size > 32000000:
                raise ValueError("Split signals")
            signals = strict_json(source.read_bytes())
            if not isinstance(signals,dict) or set(signals) - {"origin","queries","geo","crawl","history"} or signals.pop("origin",None)!=audit["origin"]:
                raise ValueError("Check signal scope")
        queries = signals.pop("queries", {})
        if not isinstance(queries,dict) or set(queries)-set(plan["graph"]):
            raise ValueError("Check query routes")
        for doc in documents:
            route=doc["url"][len(audit["origin"]):]
            if route in queries:
                doc["queries"]=queries[route]
        intent = intent_audit(dict(pages=documents))
        intent["plan_sha256"]=hashlib.sha256(files["plan.json"]).hexdigest()
        intent["skipped"]=audit["skipped"]
        intent["partial"] |= bool(audit["skipped"])
        files["intent.json"]=encode(intent)
        files["studio.html"]=review_center(dict(language=getattr(args,"language","en"),
                                      projects=[dict(intent=intent, **signals)])).encode()
        result.update(intent_pairs=len(intent["pairs"]), intent_partial=intent["partial"])
    trial = None
    if args.edits:
        if result["blocking"] or args.edits.stat().st_size > 8000000:
            raise ValueError("Incomplete plan or oversized edits")
        edits = strict_json(args.edits.read_bytes())
        if (
            not isinstance(edits, dict)
            or not edits
            or not set(edits) <= {t["source"] for t in tasks}
        ):
            raise ValueError("Unknown source")
        candidate = {}
        for name, edit in edits.items():
            raw = (root / name).read_bytes()
            if (
                not hashlib.sha256(raw).hexdigest()
                == edit["sha256"]
                == plan["sources"][name]
            ):
                raise ValueError("Baseline changed")
            before, after = edit["before"], edit["after"]
            text = raw.decode()
            if (
                not isinstance(before, str)
                or not before
                or not isinstance(after, str)
                or before == after
                or text.count(before) != 1
            ):
                raise ValueError("Require one unique literal replacement")
            candidate[name] = text.replace(before, after, 1)
        payload = encode(candidate)
        if len(payload) > 8000000:
            raise ValueError("Split large candidates")
        files["candidate.json"] = payload
        result.update(
            next_step="approve_candidate",
            candidate_sha256=hashlib.sha256(payload).hexdigest(),
        )
    elif args.candidate:
        if args.candidate.stat().st_size > 8000000:
            raise ValueError("Candidate too large")
        baseline = args.candidate.with_name("plan.json")
        if (
            not baseline.is_file()
            or baseline.is_symlink()
            or baseline.stat().st_size != len(files["plan.json"])
            or baseline.read_bytes() != files["plan.json"]
        ):
            raise ValueError("Reviewed plan changed. Draft again")
        collected = {}
        trial = rehearse(
            root,
            plan,
            args.candidate.read_bytes(),
            args.allow_source,
            args.approve_sha256,
            args.trusted_check,
            recheck=True,
            sources=args.sources,
            traffic=args.traffic,
            collect=collected,
            image=getattr(args, "check_image", None),
        )
        if collected and not trial["blocking"]:
            files["after.json"] = encode(collected)
        result.update(blocking=trial["blocking"], next_step=trial["next_step"])
        files["rehearsal.json"] = encode(trial)
        if trial["review_draft"]:
            files["PR.md"] = trial["review_draft"].encode()
    result["files"] = {
        name: hashlib.sha256(body).hexdigest() for name, body in files.items()
    }
    from gsc_dashboard import agent_review

    files["index.html"] = agent_review(
        audit, plan, result, trial, getattr(args, "language", "en")
    ).encode()
    result["files"]["index.html"] = hashlib.sha256(files["index.html"]).hexdigest()
    files["manifest.json"] = encode(dict(result, version=PRODUCER))
    output.mkdir(mode=0o700)
    for name, body in files.items():
        with (output / name).open("xb") as stream:
            os.chmod(output / name, 0o600)
            stream.write(body)
    return result
