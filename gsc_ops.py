"""Local reports from trusted aggregate exports."""
import argparse
import json
import math
import statistics
import random
import re
from pathlib import Path


def _mean(values, exact_int=False):
    if not values:
        return None
    return sum(values) / len(values) if exact_int else math.fsum(values) / len(values)


def _trimmed_mean(values):
    n = len(values)
    if n < 3:
        return None
    trim = max(1, n // 10)
    if 2 * trim >= n:
        return None
    core = sorted(values)[trim:n - trim]
    return math.fsum(core) / len(core)


def _leave_one_out_range(values):
    n = len(values)
    if n < 2:
        return None
    hi = max(range(n), key=values.__getitem__)
    lo = min(range(n), key=values.__getitem__)
    without_max = math.fsum(values[i] for i in range(n) if i != hi) / (n - 1)
    without_min = math.fsum(values[i] for i in range(n) if i != lo) / (n - 1)
    return [without_max, without_min]


def _sensitivity_summary(eligible, complete, exact_int=False):
    eligible_mean = _mean(eligible, exact_int)
    complete_mean = _mean(complete, exact_int)
    return {
        "eligible_mean": eligible_mean,
        "eligible_median": float(statistics.median(eligible)) if eligible else None,
        "eligible_trimmed_mean": _trimmed_mean(eligible),
        "eligible_leave_one_out": _leave_one_out_range(eligible),
        "complete_mean": complete_mean,
        "complete_median": float(statistics.median(complete)) if complete else None,
        "exclusion_shift": (eligible_mean - complete_mean
                            if eligible_mean is not None and complete_mean is not None else None),
    }


def _paired_bootstrap(abs_diffs, rel_diffs):
    n = len(abs_diffs)
    rng = random.Random(42)
    indices = range(n)
    abs_samples = []
    rel_samples = []
    for _ in range(2000):
        picked = rng.choices(indices, k=n)
        abs_samples.append(sum(abs_diffs[i] for i in picked) / n)
        rel_samples.append(math.fsum(rel_diffs[i] for i in picked) / n)
    abs_samples.sort()
    rel_samples.sort()
    return [abs_samples[49], abs_samples[1949]], [rel_samples[49], rel_samples[1949]]


def _metric_status(ci):
    low, high = ci
    if low > 0:
        return "positive"
    if high < 0:
        return "negative"
    return "inconclusive"


def cohort(data):
    if (not re.fullmatch("[0-9a-f]{7,64}", data["commit"])
            or type(data["days"]) is not int or data["days"] not in (7, 14, 28)):
        raise ValueError
    primary_metric = data.get("primary_metric", "relative")
    if type(primary_metric) is not str or primary_metric not in ("relative", "absolute"):
        raise ValueError
    pairs = data["pairs"]
    if not pairs or any(len(p) != 2 for p in pairs):
        raise ValueError
    ids = [page for pair in pairs for page in pair]
    if len(ids) != len(set(ids)) or len(ids) > 2000:
        raise ValueError
    pages = data["pages"]
    reasons = set()
    excluded_reasons = {}
    excluded_pairs = 0
    missing_pairs = 0
    missing_pages = 0
    incomplete_windows = 0
    zero_baseline_pairs = 0
    baseline_ratios = []
    abs_diffs = []
    rel_diffs = []
    complete_abs = []
    complete_rel = []
    overlap = data.get("overlap")
    if overlap is False:
        overlap_status = "clear"
    elif overlap is True:
        overlap_status = "overlapping"
    else:
        overlap_status = "unknown"
    if overlap_status != "clear":
        reasons.add("overlap_or_unknown")
    if len(pairs) < 10:
        reasons.add("small_sample")
    for pair in pairs:
        rows = []
        pair_missing = False
        for page in pair:
            if page not in pages or pages[page] is None:
                missing_pages += 1
                pair_missing = True
                continue
            row = pages[page]
            if not row or len(row) != 3 or None in row:
                incomplete_windows += 1
                pair_missing = True
                continue
            rows.append(row)
        if pair_missing:
            missing_pairs += 1
            reasons.add("missing_window")
            excluded_reasons["missing_window"] = excluded_reasons.get("missing_window", 0) + 1
            excluded_pairs += 1
            continue
        if any(type(x) is not int or not 0 <= x <= 10**12 for row in rows for x in row):
            raise ValueError
        (a, b, c), (x, y, z) = rows
        pair_reasons = []
        if min(a, b, x, y) < 20:
            pair_reasons.append("low_volume")
        if 10 * abs(b * max(x, 1) - y * max(a, 1)) > max(a, 1) * max(x, 1):
            pair_reasons.append("pretrend")
        if max(b, y) > 2 * min(b, y):
            pair_reasons.append("poor_match")
        abs_diff = (c - b) - (z - y)
        complete_abs.append(abs_diff)
        rel_diff = None
        if b > 0 and y > 0:
            rel_diff = 100.0 * ((c - b) * y - (z - y) * b) / (b * y)
            complete_rel.append(rel_diff)
            baseline_ratios.append(max(b, y) / min(b, y))
        else:
            zero_baseline_pairs += 1
        if pair_reasons:
            excluded_pairs += 1
            for reason in pair_reasons:
                reasons.add(reason)
                excluded_reasons[reason] = excluded_reasons.get(reason, 0) + 1
            continue
        abs_diffs.append(abs_diff)
        rel_diffs.append(rel_diff)
    screening_passed = not reasons
    sensitivity = {
        "screening_passed": screening_passed,
        "eligible_pairs": len(abs_diffs),
        "complete_pairs": len(complete_abs),
        "complete_relative_pairs": len(complete_rel),
        "zero_baseline_pairs": zero_baseline_pairs,
        "baseline_ratio_max": max(baseline_ratios) if baseline_ratios else None,
        "relative": _sensitivity_summary(rel_diffs, complete_rel),
        "absolute": _sensitivity_summary(abs_diffs, complete_abs, exact_int=True),
    }
    report = {
        "commit": data["commit"],
        "days": data["days"],
        "pairs": len(pairs),
        "status": "inconclusive",
        "decision": "inconclusive",
        "reasons": sorted(reasons),
        "primary_metric": primary_metric,
        "overlap_status": overlap_status,
        "eligible_pairs": len(abs_diffs),
        "excluded_pairs": excluded_pairs,
        "excluded_reasons": dict(sorted(excluded_reasons.items())),
        "missing": {
            "pairs": missing_pairs,
            "missing_pages": missing_pages,
            "incomplete_windows": incomplete_windows,
        },
        "sensitivity": sensitivity,
    }
    if not screening_passed:
        return report
    abs_effect = _mean(abs_diffs, exact_int=True)
    rel_effect = _mean(rel_diffs)
    abs_ci, rel_ci = _paired_bootstrap(abs_diffs, rel_diffs)
    abs_status = _metric_status(abs_ci)
    rel_status = _metric_status(rel_ci)
    metrics = {
        "relative": {
            "effect": rel_effect,
            "bootstrap95": rel_ci,
            "status": rel_status,
            "unit": "percentage_points",
        },
        "absolute": {
            "effect": abs_effect,
            "bootstrap95": abs_ci,
            "status": abs_status,
            "unit": "clicks_per_pair",
        },
    }
    primary_loo = sensitivity[primary_metric]["eligible_leave_one_out"]
    sensitivity["metrics_agree"] = rel_status == abs_status
    sensitivity["leave_one_out_crosses_zero"] = (
        primary_loo[0] <= 0 <= primary_loo[1] if primary_loo is not None else None
    )
    report.update(clicks_per_pair=abs_effect, bootstrap95=abs_ci, metrics=metrics)
    primary_status = metrics[primary_metric]["status"]
    if primary_status == "inconclusive":
        report["reasons"] = ["interval_includes_zero"]
    else:
        report["status"] = primary_status
        if sensitivity["metrics_agree"] and not sensitivity["leave_one_out_crosses_zero"]:
            report["decision"] = primary_status
    return report


def routes(data):
    inventory = set(data["files"])
    framework = data["framework"]
    if framework not in ("next", "nuxt", "astro", "react", "laravel", "wordpress", "flutter"):
        raise ValueError
    if any(not re.fullmatch(r"[\w./\[\]()-]{1,300}", f) or f.startswith("/") or ".." in f.split("/")
           for f in inventory):
        raise ValueError
    known = {}
    for url, build in data["pages"].items():
        from urllib.parse import urlsplit
        parsed = urlsplit(url)
        if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.query or parsed.fragment or parsed.username:
            raise ValueError
        slug = parsed.path.strip("/")
        explicit = data.get("manifest", {}).get(url)
        if explicit is not None:
            if explicit not in inventory:
                raise ValueError
            known[url] = explicit
            continue
        if slug and not re.fullmatch(r"[\w-]+(?:/[\w-]+)*", slug):
            continue
        base = slug + "/" if slug else ""
        paths = []
        if framework == "next":
            paths = [root + s + "." + ext for root in ("", "src/") for ext in ("tsx","jsx","ts","js")
                     for s in ("app/"+base+"page","pages/"+(slug or "index"),"pages/"+base+"index")]
        elif framework in ("nuxt", "astro"):
            root, end = ("pages/", ".vue") if framework == "nuxt" else ("src/pages/", ".astro")
            paths = [root + s + end for s in (slug or "index", base+"index")]
        matches = inventory.intersection(paths)
        if len(matches) == 1:
            known[url] = matches.pop()
    if len(set(data["pages"].values())) != len(data["pages"]):
        raise ValueError
    return {"by_url": known, "sources": {data["pages"][u]: f for u,f in known.items()},
            "unknown": sorted(data["pages"].keys() - known.keys())}


def analytics(data):
    from datetime import date
    from urllib.parse import urlsplit
    import math
    origin = data["origin"]
    host = urlsplit(origin)
    if not host.hostname or origin != "https://" + host.hostname:
        raise ValueError
    if date.fromisoformat(data["start"]) > date.fromisoformat(data["end"]):
        raise ValueError
    pages = {}
    skipped = 0
    for path, sessions, events in data["rows"]:
        if not path.startswith("/") or path.startswith("//") or any(c in path for c in "?#\\\\") or not path.isprintable():
            skipped += 1
            continue
        if (origin+path in pages or type(sessions) is not int or sessions < 0
                or type(events) not in (float,int) or events < 0 or not math.isfinite(events)):
            raise ValueError
        pages[origin+path] = {"sessions": sessions, "key_events": events,
                              "events_per_session": events/sessions if sessions else None}
    return dict(start=data["start"], end=data["end"], pages=pages, skipped=skipped,
                coverage=data.get("coverage","unknown"), channel="Organic Search")


def fetch_analytics(data, service, prop):
    from urllib.parse import urlsplit
    analytics(dict(data, rows=[]))
    if not re.fullmatch("[1-9][0-9]{0,19}", prop):
        raise ValueError
    body = {"dateRanges":[{"startDate":data["start"],"endDate":data["end"]}],
            "dimensions":[{"name":"landingPage"}],
            "metrics":[{"name":"sessions"},{"name":"keyEvents"}],
            "dimensionFilter":{"andGroup":{"expressions":[
                {"filter":{"fieldName":key,"stringFilter":{"matchType":"EXACT","value":value}}}
                for key,value in [("hostName",urlsplit(data["origin"]).hostname),
                                  ("sessionDefaultChannelGroup","Organic Search")]]}},
            "limit":"25000"}
    response = service.properties().runReport(property="properties/"+prop, body=body).execute()
    rows = [(r["dimensionValues"][0]["value"],int(r["metricValues"][0]["value"]),
             float(r["metricValues"][1]["value"])) for r in response.get("rows",[])]
    meta = response.get("metadata",{})
    return analytics(dict(data, rows=rows, coverage={
        "capped":response.get("rowCount",0)>len(rows),
        "thresholded":meta.get("subjectToThresholding"),
        "other":meta.get("dataLossFromOtherRow"), "timezone":meta.get("timeZone")}))


def analytics_live(data):
    import os
    from google.oauth2.service_account import Credentials
    from googleapiclient.discovery import build
    try:
        creds = Credentials.from_service_account_file(os.environ["SERPWEFT_GA_KEY"],
                    scopes=["https://www.googleapis.com/auth/analytics.readonly"])
        service = build("analyticsdata","v1beta",credentials=creds, static_discovery=True)
        return fetch_analytics(data,service,os.environ["SERPWEFT_GA_PROPERTY"])
    except Exception:
        raise SystemExit("Check the separate Analytics reader, property and report settings.") from None


def bulk(data):
    import csv
    from datetime import date
    from gsc_verify import normalize_url
    routes = {normalize_url(k):v for k,v in data["pages"].items()}
    if len(routes) != len(data["pages"]) or len(set(routes.values())) != len(routes):
        raise ValueError
    end = date.fromisoformat(data["through"])
    total = missed = count = 0
    weights = {}
    with open(data["csv"], encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["url","clicks"]:
            raise ValueError
        for row in reader:
            clicks = int(row["clicks"])
            if clicks < 0 or None in row:
                raise ValueError
            total += clicks
            count += 1
            name = routes.get(normalize_url(row["url"]))
            if name is None:
                missed += clicks
            else:
                weights[name] = weights.get(name,0) + clicks
    if total <= missed:
        raise ValueError
    return dict(weights=weights, through=end.isoformat(), returned_clicks=total,
                unmatched_clicks=missed, rows=count, capped=data.get("capped"), source="bulk")


def alerts(data):
    from datetime import date, timedelta
    today = date.fromisoformat(data["through"])
    clicks = [data["clicks"].get((today-timedelta(days=7*i)).isoformat()) for i in range(5)]
    if any(x is not None and (type(x) is not int or x < 0) for x in clicks):
        raise ValueError
    signals = []
    baseline = None if None in clicks[1:] else statistics.median(clicks[1:])
    if None in clicks or baseline < 20:
        signals.append("insufficient_history")
    elif clicks[0] <= .7 * baseline and baseline-clicks[0] >= 10:
        signals.append("traffic_drop")
    if "review" in data:
        blocking = data["review"]["blocking"]
        if type(blocking) is not int or blocking < 0:
            raise ValueError
        if blocking:
            signals.append("blocking_regression")
    return dict(through=today.isoformat(), alerts=signals, baseline=baseline, clicks=clicks[0])


def review(data):
    """Bind the current comparison to a host-supplied revision and one exact route."""
    from tempfile import TemporaryDirectory
    from gsc_verify import analyze
    if not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", data["commit"]) or not data["page"]:
        raise ValueError
    options = dict(data.get("options", {}))
    if options.keys() - {"url-style","sitemap","headers","deployment","device","redirects","policy",
                         "parse-cache","weights","sources","max-risk-share","max-affected","profile"}:
        raise ValueError
    for name in ("before","after","sitemap","headers","deployment","redirects","policy","parse-cache","weights","sources"):
        value = data.get(name) if name in ("before","after") else options.get(name)
        if value is not None:
            path=Path(value)
            # macOS exposes system temp roots through /var and /tmp.
            if path.is_absolute() and len(path.parts)>2 and path.parts[1] in {"var","tmp"}:
                root=Path(*path.parts[:2])
                if root.is_symlink() and root.resolve()==Path("/private")/root.name:
                    path=root.resolve().joinpath(*path.parts[2:])
            if ".." in path.parts or any(p.is_symlink() for p in (path,*path.parents)):
                raise ValueError("Use direct paths without parent traversal or symlinks")
    options.setdefault("profile","balanced")
    options.update({k:data[k] for k in ("base","before","after")})
    with TemporaryDirectory() as tmp:
        args = ["--"+k+"="+str(v) for k,v in options.items()]
        entries = data.get("entrypoints", [])
        if not isinstance(entries, list) or any(not isinstance(url, str) for url in entries):
            raise ValueError
        args.extend("--entrypoint="+url for url in entries)
        args.append("--graph="+str(Path(tmp)/"graph.json"))
        if "sitemap" in options:
            args.append("--sitemap-coverage")
        result, _ = analyze(args, data["page"])
    result["commit"] = data["commit"]
    result["profile"] = options["profile"]
    return result


def evidence(report, commit, page):
    import hashlib
    if (not commit or not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}",commit)
            or report["commit"] != commit or report["focus"]["url"] != page):
        raise ValueError
    findings = report["regressions"]
    if not isinstance(findings, list) or any(r.get("level") not in ("error", "warning") for r in findings):
        raise ValueError("Unknown review severity")
    if (type(report["blocking"]) is not int or
            report["blocking"] != sum(r["level"] == "error" for r in findings)):
        raise ValueError
    codes = sorted({r["code"] for r in findings if r.get("file") == report["focus"]["file"]})
    if any(not re.fullmatch("[a-z0-9_]{1,100}", c) for c in codes):
        raise ValueError
    raw = json.dumps(report,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    observed = report["evidence"]
    if any(type(observed[k]) is not int or not 0 <= observed[k] <= observed["routes"]
           for k in ("routes", "status_observed", "render_observed")):
        raise ValueError("Invalid coverage")
    gaps = [k for k in ("status_observed","render_observed") if observed[k] < observed["routes"]]
    if not observed["routes"] or report.get("after_pages",observed["routes"]) != observed["routes"]:
        gaps.append("route_count")
    return dict(commit=commit, review_sha256=hashlib.sha256(raw).hexdigest(),
                blocking=report["blocking"], page_codes=codes[:20], incomplete=gaps)


def run_value(data):
    from gsc_value import value_report
    return value_report(data)


def run_portfolio(data):
    from gsc_portfolio import portfolio
    return portfolio(data)


def run_sites(data):
    from gsc_portfolio import sites
    return sites(data)


def run_frameworks(data):
    from gsc_frameworks import frameworks
    return frameworks(data)


def run_performance(data):
    from gsc_performance import performance
    return performance(data)


def run_competition(data):
    from gsc_competition import competition
    if "reports" in data:
        from gsc_competition import import_reports
        data=import_reports(data)
    return competition(data)


def run_visibility(data):
    from gsc_visibility import visibility
    return visibility(data)


def run_workspace(data):
    from gsc_workspace import workspace
    return workspace(data)


def run_watch(data):
    from gsc_live import watch
    return watch(data)


def run_provider(data):
    from gsc_live import provider
    return provider(data)


def network(data):
    from collections import deque
    from gsc_page import page_in_property
    from gsc_opportunities import links

    graph, site, start = data["graph"], data["site_url"], data["start"]
    if start not in graph or not all(page_in_property(site, url) for url in graph):
        raise ValueError("Check graph scope")
    depth = {start: 0}
    queue = deque([start])
    incoming = {url: set() for url in graph}
    edges = {}
    for url, entry in graph.items():
        edges[url] = set(entry["targets"]).intersection(graph) - set(
            entry.get("nofollow", [])
        )
        for target in edges[url]:
            incoming[target].add(url)
    while queue:
        url = queue.popleft()
        for target in sorted(edges[url]):
            if target not in depth:
                depth[target] = depth[url] + 1
                queue.append(target)
    pages = [
        dict(url=url, depth=depth.get(url), incoming=len(incoming[url]))
        for url in sorted(graph)
    ]
    target = data.get("target", start)
    rows = data.get("rows", [])
    if target not in graph or any(row["keys"][1] not in graph for row in rows):
        raise ValueError("Queries outside graph")
    suggestions = links(rows, target, incoming[target], 10)
    known = {row["keys"][0].casefold().strip() for row in rows}
    gaps = sorted(
        {
            term.strip()
            for term in data.get("competitor_queries", [])
            if term.strip() and term.strip().casefold() not in known
        }
    )
    return dict(
        pages=pages,
        unreached=len(graph) - len(depth),
        suggestions=suggestions,
        potential_gaps=gaps[:50],
        gap_count=len(gaps),
    )


def run_lessons(data):
    from gsc_experiments import lessons

    return lessons(data["site_url"], data["page"], data["kind"], data.get("days", 28))


def run_brief(data):
    from gsc_dashboard import brief
    return brief(data)


def run_dashboard(data):
    from gsc_dashboard import dashboard

    return dashboard(data)


def _wilson(hits, total):
    if not total:
        return None
    p = hits / total
    z = 1.959963984540054
    mid = p + z*z / (2*total)
    margin = z * math.sqrt((p*(1-p)+z*z/(4*total))/total)
    scale = 1 + z*z/total
    return [max(0,(mid-margin)/scale),min(1,(mid+margin)/scale)]


def pilot(data):
    """Score adjudicated evidence without mixing in pending or synthetic cases."""
    sites, prs, ids = set(), set(), set()
    real = wrong = missed = settled = tracked = 0
    durations = []
    for row in data["reviews"]:
        key = (row["project"], row["pr"])
        if (
            not all(isinstance(k, str) and k.strip() for k in key)
            or key in prs
            or type(row["seconds"]) not in (float, int)
            or not 0 <= row["seconds"] < 1e7
        ):
            raise ValueError("Invalid or duplicate PR")
        prs.add(key)
        sites.add(key[0])
        durations.append(row["seconds"])
        status = row.get("followup", "pending")
        if status not in ("pending", "due", "measured", "not_deployed"):
            raise ValueError("Invalid milestone")
        settled += status in ("due", "measured")
        tracked += status == "measured"
        for label in row["labels"]:
            uid = (*key, label["id"])
            verdict = label["verdict"]
            if (
                uid in ids
                or not isinstance(uid[-1], str)
                or not uid[-1].strip()
                or verdict not in ("confirmed", "false_alarm", "intentional", "missed")
            ):
                raise ValueError("Invalid label")
            ids.add(uid)
            real += verdict == "confirmed"
            wrong += verdict in ("false_alarm", "intentional")
            missed += verdict == "missed"
    rules = {}
    paired = disputed = field_due = 0
    critical_hits = critical_missed = 0
    rollbacks = deployments = unknown_rollbacks = pending = 0
    field_seconds = []
    field_projects = set()
    field_reviews = field_count = field_hits = field_wrong = field_missed = 0
    measured_projects = set()
    for row in data["reviews"]:
        if row.get("production") is not True or row.get("simulated") or not row["labels"]:
            continue
        if not isinstance(row.get("reviewer"), str) or not row["reviewer"].strip():
            raise ValueError("A reviewer is required for field labels")
        field_projects.add(row["project"])
        field_reviews += 1
        field_due += row.get("followup") == "due"
        field_seconds.append(row["seconds"])
        pending += row.get("followup","pending")=="pending"
        if row.get("followup") in ("due","measured"):
            deployments += 1
            if "rolled_back" not in row:
                unknown_rollbacks += 1
            elif type(row["rolled_back"]) is not bool:
                raise ValueError("Expected rollback flag")
            else:
                rollbacks += int(row["rolled_back"])
        other = row.get("second_reviewer")
        if other is not None and (not isinstance(other,str) or not other.strip()
                or other.strip().casefold()==row["reviewer"].strip().casefold()):
            raise ValueError("Choose distinct reviewers")
        if row.get("followup") == "measured":
            measured_projects.add(row["project"])
        for label in row["labels"]:
            if type(label.get("critical",False)) is not bool:
                raise ValueError("Expected critical flag")
            if label.get("critical"):
                critical_hits += label["verdict"]=="confirmed"
                critical_missed += label["verdict"]=="missed"
            if "second_verdict" in label:
                if not other or label["second_verdict"] not in ("confirmed","missed","intentional","false_alarm"):
                    raise ValueError("Check second verdict and reviewer")
                paired += 1
                disputed += label["second_verdict"] != label["verdict"]
            rule = label["rule"]
            if not isinstance(rule,str) or not rule.strip():
                raise ValueError("Missing rule")
            counts = rules.setdefault(rule,dict(confirmed=0,false_alarm=0,intentional=0,missed=0))
            counts[label["verdict"]] += 1
            field_count += 1
            field_hits += label["verdict"]=="confirmed"
            field_wrong += label["verdict"] in ("false_alarm","intentional")
            field_missed += label["verdict"]=="missed"
    for counts in rules.values():
        tp,fp,fn = counts["confirmed"],counts["false_alarm"]+counts["intentional"],counts["missed"]
        counts.update(precision_ci95=_wilson(tp,tp+fp), recall_ci95=_wilson(tp,tp+fn),
                      false_alert_share=fp/(tp+fp) if tp+fp else None,
                      miss_share=fn/(tp+fn) if tp+fn else None)
    reviewed = field_hits+field_wrong
    enough_field = len(field_projects)>=5 and field_reviews>=100 and field_count>=500
    field_ready = (enough_field and not field_missed and field_hits>=0.95*reviewed
                   and measured_projects == field_projects and not field_due and not disputed)
    critical_n = critical_hits+critical_missed
    checks = dict(projects=len(field_projects)>=5, changes=field_reviews>=100, labels=field_count>=500,
                  paired=paired==field_count and paired>0, agreement=not disputed,
                  followup=bool(field_projects) and measured_projects==field_projects and not field_due and not pending,
                  rollback_data=bool(deployments) and not unknown_rollbacks,
                  critical_recall=bool(critical_n) and critical_hits>=0.98*critical_n,
                  alert_quality=bool(reviewed) and field_wrong<0.02*reviewed)
    independent = dict(checks=checks, decision="review_candidate" if all(checks.values()) else "hold",
        unmet=[key for key,value in checks.items() if not value],
        critical_cases=critical_n,critical_recall=critical_hits/critical_n if critical_n else None,
        critical_recall_ci95=_wilson(critical_hits,critical_n),
        false_alert_share=field_wrong/reviewed if reviewed else None,
        deployed=deployments,rollback_unknown=unknown_rollbacks,
        rollback_share=rollbacks/deployments if deployments and not unknown_rollbacks else None,
        pending=pending, p95_seconds=sorted(field_seconds)[math.ceil(len(field_seconds)*0.95)-1] if field_seconds else None)
    precision = real / (real + wrong) if real + wrong else None
    sufficient = len(sites)>=5 and len(prs)>=100 and len(ids)>=200 and tracked>0
    precision_ok = sufficient and real+wrong>=200 and precision>=0.95
    ready = precision_ok and tracked==settled and not missed
    return dict(
        independent_gate=independent,
        field=dict(paired=paired, disagreements=disputed, agreement=1-disputed/paired if paired else None,
                   unpaired=field_count-paired, outstanding=field_due, projects=len(field_projects),reviews=field_reviews,labels=field_count,
                   measured_projects=len(measured_projects),rules=rules,
                   precision_ci95=_wilson(field_hits,reviewed),
                   readiness="review_candidate" if field_ready else "hold" if enough_field else "insufficient_evidence"),
        projects=len(sites),
        reviews=len(prs),
        labels=len(ids),
        confirmed=real,
        unnecessary_blocks=wrong,
        missed=missed,
        precision=precision,
        recall=real / (real + missed) if real + missed else None,
        measured_28d=tracked,
        due_28d=settled,
        followup_share=tracked / settled if settled else None,
        p95_seconds=sorted(durations)[math.ceil(len(durations) * 0.95) - 1]
        if durations
        else None,
        sample_target_met=sufficient,
        precision_target_met=precision_ok,
        precision_ci95=_wilson(real,real+wrong),
        recall_ci95=_wilson(real,real+missed),
        readiness="insufficient_evidence" if not sufficient or real+wrong<200 else
                  "review_candidate" if ready else "hold",
    )


def run_match(data):
    from gsc_study import match_controls
    return match_controls(data)


def run_normalize(data):
    from gsc_live import normalize_provider
    return normalize_provider(data)


def run_repair_check(data):
    from gsc_workspace import repair_check
    return repair_check(data)


def run_watch_plan(data):
    from gsc_live import watch_plan
    return watch_plan(data)


def run_geo(data):
    from gsc_visibility import geo
    return geo(data)


def run_outcomes(data):
    from gsc_study import business_outcomes
    return business_outcomes(data)


from gsc_live import crawl_diff, pulse_history, geo_sample, provider_batch, incident_history, crawl, crawl_many, provider_check, pulse
from gsc_visibility import geo_history, geo_track
from gsc_verify import content_map
from gsc_competition import reconcile
from gsc_evidence import page_summary, devices, inventory, render_review

from gsc_competition import provider_matrix, market_history, market_portfolio

def run_follow_up(data):
    from gsc_study import follow_up
    return follow_up(data)


def run_simulation(data):
    from gsc_workspace import simulate_links
    return simulate_links(data)


from gsc_browser import browser_crawl
from gsc_evidence import intent_audit

def studio(data):
    from gsc_dashboard import review_center
    return review_center(data)


def field_gate(data):
    """Require two externally trusted signatures per measured production review."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from datetime import date, datetime, timezone
    from gsc_release import strict_json
    import re, os

    path = Path(os.environ["SERPWEFT_REVIEW_KEYS"])
    if not path.is_absolute() or path.is_symlink() or path.stat().st_size > 100000:
        raise ValueError("Select trusted reviewer public keys")
    keys = strict_json(path.read_bytes())
    if not isinstance(keys, dict):
        raise ValueError("Expected reviewer map")
    rows = data["reviews"]
    if not isinstance(rows, list) or len(rows) > 10000:
        raise ValueError("Invalid review set")
    today = datetime.now(timezone.utc).date()
    seen = set()
    projects = {}
    for row in rows:
        if (
            row.get("production") is not True
            or row.get("simulated") is not False
            or row.get("followup") != "measured"
            or not row["labels"]
            or not re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", row["commit"])
        ):
            raise ValueError("Expected measured production evidence")
        deployed = date.fromisoformat(row["deployed_on"])
        measured = date.fromisoformat(row["measured_on"])
        if measured > today or (measured - deployed).days < 28:
            raise ValueError("Incomplete follow-up")
        project = row["project"].strip().casefold()
        if projects.setdefault(project, row["project"]) != row["project"]:
            raise ValueError("Normalize project IDs")
        key = project, row["commit"]
        pr = project, row["pr"].strip().casefold()
        if key in seen or pr in seen:
            raise ValueError("Repeated evidence")
        seen.update((key, pr))
        message = (
            b"serpweft-review-v1\n"
            + json.dumps(
                {k: v for k, v in row.items() if k != "signatures"},
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=True,
                allow_nan=False,
            ).encode()
        )
        reviewers = [row["reviewer"], row["second_reviewer"]]
        public = [bytes.fromhex(keys[name]) for name in reviewers]
        if len(set(public)) < 2:
            raise ValueError("Two independent keys required")
        for name, raw in zip(reviewers, public):
            try:
                Ed25519PublicKey.from_public_bytes(raw).verify(
                    bytes.fromhex(row["signatures"][name]), message
                )
            except InvalidSignature as exc:
                raise ValueError("Signed review changed") from exc
    report = pilot(data)
    gate = report["independent_gate"]
    field = report["field"]
    checks = dict(
        gate["checks"],
        projects=field["projects"] >= 10,
        labels=field["labels"] >= 1000,
        critical_recall=(gate["critical_recall"] or 0) >= 0.99,
        alert_quality=gate["false_alert_share"] is not None
        and gate["false_alert_share"] < 0.01,
    )
    return dict(
        checks=checks,
        verified_reviews=len(rows),
        blocking=int(not all(checks.values())),
        decision="human_review" if all(checks.values()) else "hold",
        auto_publish=False,
        requests=0,
    )

COMMANDS = {
    "field-gate": field_gate,
    "studio": studio,
    "browser-crawl": browser_crawl,
    "intent-audit": intent_audit,
    "follow-up": run_follow_up,
    "simulate-links": run_simulation,
    "pulse-history": pulse_history,
    "pulse": pulse,
    "geo-sample": geo_sample,
    "provider-batch": provider_batch,
    "market-portfolio": market_portfolio,
    "provider-matrix": provider_matrix,
    "market-history": market_history,
    "geo-track": geo_track,
    "provider-check": provider_check,
    "repair-check": run_repair_check,
    "crawl": crawl,
    "crawl-diff": crawl_diff,
    "crawl-many": crawl_many,
    "incident-history": incident_history,
    "geo-history": geo_history,
    "content-map": content_map,
    "reconcile": reconcile,
    "inventory": inventory,
    "devices": devices,
    "render-review": render_review,
    "page-summary": page_summary,
    "outcomes":run_outcomes,
    "geo":run_geo,
    "watch-plan":run_watch_plan,
    "normalize": run_normalize,
    "match": run_match,
    "pilot": pilot,
    "brief": run_brief,
    "dashboard": run_dashboard,
    "lessons": run_lessons,
    "network": network,
    "provider": run_provider,
    "watch": run_watch,
    "workspace": run_workspace,
    "visibility": run_visibility,
    "competition": run_competition,
    "performance": run_performance,
    "frameworks": run_frameworks,
    "sites": run_sites,
    "portfolio": run_portfolio,
    "value": run_value,
    "review": review,
    "alerts": alerts,
    "bulk": bulk,
    "analytics": analytics,
    "analytics-live": analytics_live,
    "cohort": cohort,
    "routes": routes,
}


def main(argv=None):
    import sqlite3
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=[*COMMANDS, "release", "verify-release", "doctor"])
    parser.add_argument("input", type=Path, nargs="?")
    parser.add_argument(
        "--output", type=Path, help="New private HTML file or release folder"
    )
    parser.add_argument("--append", type=Path, action="append", help="Authorized daily GEO export")
    parser.add_argument("--inbox", type=Path, help="Directory of authorized daily observations")
    parser.add_argument("--market-inbox", type=Path, help="Refresh a GEO panel with matching daily market exports")
    parser.add_argument("--through", help="Expected final day, inclusive")
    args = parser.parse_args(argv)
    if args.market_inbox and (args.operation!="geo-track" or not args.inbox):
        parser.error("Use --market-inbox with geo-track --inbox and --through")
    render_chunks = args.operation == "render-review" and args.inbox and not (
        args.through or args.append or args.output)
    if not render_chunks and (args.inbox or args.through) and (args.operation not in ("geo-track","market-history") or not args.inbox or not args.through
                                      or args.append or args.output):
        parser.error("Use geo-track or market-history PANEL --inbox DIR --through YYYY-MM-DD")
    if args.append and (args.operation != "geo-track" or not args.output):
        parser.error("Use geo-track PANEL --append EXPORT --output NEW_PANEL")
    if args.operation == "doctor":
        import sys
        from importlib.util import find_spec
        from gsc_release import PRODUCER
        if args.input or args.output:
            parser.error("Doctor takes no files")
        print(json.dumps(dict(version=PRODUCER, python=sys.version.split()[0],
                    mcp_available=find_spec("mcp") is not None,
                    playwright_available=find_spec("playwright") is not None,
                    next_command="serpweft-ops dashboard examples/dashboard.json --output review.html")))
        return
    if not args.input:
        parser.error("Supply an input file")
    if bool(args.output) != (args.operation in ("dashboard", "brief", "release", "studio") or bool(args.append)):
        parser.error("Supply --output for dashboard, brief, studio or release")
    try:
        if args.operation in ("release", "verify-release"):
            from gsc_release import prepare, verify, strict_json

            if args.operation == "release":
                report = prepare(
                    strict_json(args.input.read_text(encoding="utf-8-sig")), args.output
                )
            else:
                report = verify(args.input)
            print(json.dumps(report, allow_nan=False))
            if args.operation == "release" and (report["blocking"] or report["decision"] in ("rejected","hold")):
                raise SystemExit(1)
            return
        from gsc_release import strict_json
        loader = strict_json if args.operation in ("field-gate","studio","browser-crawl","pulse-history", "market-portfolio", "geo-sample", "provider-batch", "follow-up", "simulate-links", "render-review", "market-history", "pulse", "repair-check", "provider-check", "provider-matrix", "geo-track") else json.loads
        data = loader(args.input.read_text(encoding="utf-8-sig"))
        if render_chunks:
            from gsc_evidence import render_inbox
            report = render_inbox(data,args.inbox)
        elif args.inbox and args.operation=="market-history":
            from gsc_competition import market_inbox
            report = market_inbox(data, args.inbox, args.through)
        elif args.inbox:
            from gsc_visibility import geo_inbox
            if args.market_inbox:
                from gsc_competition import market_batches
                data["market"] = market_batches(data["market"],args.market_inbox,args.through)
            report = geo_inbox(data, args.inbox, args.through)
            if args.market_inbox:
                days = {row["day"] for row in report["market"]["rows"]}
                report["market"]["unmatched_days"] = sorted(set(report["market"]["unmatched_days"]) | ({r["date"] for r in report["daily"]}-days))
                if report["market"]["unmatched_days"]:
                    report["blocking"] = 1
        elif args.append:
            from gsc_visibility import geo_import
            batches = (strict_json(path.read_bytes()) for path in args.append)
            report = json.dumps(geo_import(data, batches), allow_nan=False)
        else:
            report = COMMANDS[args.operation](data)
        if args.output:
            import os

            with args.output.open("x", encoding="utf8") as stream:
                os.chmod(args.output, 0o600)
                stream.write(report)
            return
        print(json.dumps(report, allow_nan=False))
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OSError,
        OverflowError,
        IndexError,
        RecursionError,
        sqlite3.Error,
    ):
        parser.error("Check private input format and required fields.")
    if args.operation == "pulse" and (report["deferred_until"] or report["blocked"] or report["retries"]):
        raise SystemExit(1)
    if args.operation in ("watch","pulse") and report["new_alerts"]:
        raise SystemExit(1)
    if args.inbox and report["blocking"]:
        raise SystemExit(1)
    if args.operation in ("market-portfolio","provider-batch","browser-crawl","field-gate") and report.get("blocking"):
        raise SystemExit(1)
    if args.operation in ("render-review", "review", "performance", "devices", "repair-check", "provider-check", "provider-matrix", "geo-track") and report["blocking"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
