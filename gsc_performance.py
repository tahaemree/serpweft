"""Offline Lighthouse (lab) and CrUX (field) budget and regression checks."""

from datetime import date
import math, re, statistics
from urllib.parse import urlsplit
from gsc_verify import normalize_url

FORM_FACTORS = {"mobile": "mobile", "phone": "mobile", "desktop": "desktop", "tablet": "tablet"}
LAB_AUDITS = {
    "lcp_ms": "largest-contentful-paint",
    "cls": "cumulative-layout-shift",
    "tbt_ms": "total-blocking-time",
}
FIELD_METRICS = {
    "lcp_ms": "largest_contentful_paint",
    "cls": "cumulative_layout_shift",
    "inp_ms": "interaction_to_next_paint",
}
DEFAULT_BUDGETS = {
    "lab": {"score_min": 90.0, "lcp_ms": 2500.0, "cls": 0.1, "tbt_ms": 200.0},
    "field": {"lcp_ms": 2500.0, "cls": 0.1, "inp_ms": 200.0},
}
DEFAULT_THRESHOLDS = {
    "lab": {"score_drop": 5.0, "lcp_ms": 250.0, "cls": 0.05, "tbt_ms": 50.0},
    "field": {"lcp_ms": 250.0, "cls": 0.05, "inp_ms": 50.0},
}
B_SCHEMA = {
    "lab": {"score_min": 100.0, "lcp_ms": None, "cls": None, "tbt_ms": None},
    "field": {"lcp_ms": None, "cls": None, "inp_ms": None},
}
T_SCHEMA = {
    "lab": {"score_drop": 100.0, "lcp_ms": None, "cls": None, "tbt_ms": None},
    "field": {"lcp_ms": None, "cls": None, "inp_ms": None},
}
LIMITATIONS = [
    "Lab (Lighthouse) and field (CrUX) metrics stay separate; lab TBT never substitutes for field INP.",
    "CrUX API responses omit raw sample counts and return NOT_FOUND for low-traffic URLs or origins.",
    "Repeated lab runs use the median of valid runs; missing or errored metrics remain null.",
]
_NAME_RE = re.compile(r"[A-Za-z0-9_.-]{1,64}")


def _num(val, max_val=None, allow_str=False):
    if allow_str and type(val) is str:
        try:
            val = float(val.strip())
        except ValueError:
            return None
    if (
        type(val) not in (int, float)
        or not math.isfinite(val)
        or val < 0
        or (max_val is not None and val > max_val)
    ):
        return None
    return 0.0 if val == 0 else float(val)


def _clean_url(url, strict=True):
    ok = type(url) is str and 0 < len(url) <= 2048 and not any(c.isspace() or ord(c) < 32 for c in url)
    try:
        parts = urlsplit(url) if ok else None
    except ValueError:
        parts = None
    if (
        parts
        and parts.scheme in ("http", "https")
        and parts.hostname
        and parts.username is None
        and not parts.fragment
    ):
        return normalize_url(url)
    if strict:
        raise ValueError("invalid url")
    return None


def _norm_ff(val, strict=True):
    if type(val) is str and val.strip().lower() in FORM_FACTORS:
        return FORM_FACTORS[val.strip().lower()]
    if strict:
        raise ValueError("invalid form_factor")
    return None


def _merge_rules(base, override, schema, allow_none):
    if override is None:
        return {s: dict(base[s]) for s in schema}
    if type(override) is not dict or override.keys() - schema.keys():
        raise ValueError("invalid rule section")
    merged = {}
    for sec, keys in schema.items():
        cur, raw = dict(base[sec]), override.get(sec)
        if raw is not None:
            if type(raw) is not dict or raw.keys() - keys.keys():
                raise ValueError("invalid metric key")
            for k, v in raw.items():
                n = None if (v is None and allow_none) else _num(v, max_val=keys[k])
                if n is None and not (v is None and allow_none):
                    raise ValueError("invalid metric value")
                cur[k] = n
        merged[sec] = cur
    return merged


def _iso_date(obj):
    vals = [obj.get(k) for k in ("year", "month", "day")] if type(obj) is dict else []
    try:
        return date(*vals).isoformat() if len(vals) == 3 and all(type(v) is int for v in vals) else None
    except ValueError:
        return None


def _rnd(metric, val):
    return round(val, 4 if metric == "cls" else 2)


def _parse_lab(raw, url, ff, side, min_runs, caveats):
    if raw is None or raw == []:
        caveats.add(f"{side}_lab_missing")
        return None
    runs = [raw] if type(raw) is dict else raw
    if type(runs) is not list:
        raise ValueError("lighthouse must be object or list")
    buckets, errors = {k: [] for k in ("score", *LAB_AUDITS)}, []
    for run in runs:
        if type(run) is not dict:
            raise ValueError("lighthouse run must be object")
        rt = run.get("runtimeError")
        if type(rt) is dict and rt.get("code") not in (None, "", "NO_ERROR"):
            errors.append(str(rt["code"])[:80])
            continue
        cats, audits = run.get("categories"), run.get("audits")
        if type(cats) is not dict or type(audits) is not dict:
            errors.append("invalid_report")
            continue
        r_url = run.get("finalDisplayedUrl") or run.get("finalUrl") or run.get("requestedUrl")
        if r_url is not None and _clean_url(r_url, False) != url:
            caveats.add(f"{side}_lab_url_mismatch")
        cfg = run.get("configSettings")
        if type(cfg) is dict:
            r_ff = cfg.get("formFactor") or cfg.get("emulatedFormFactor")
            if r_ff is not None and _norm_ff(r_ff, False) != ff:
                caveats.add(f"{side}_lab_form_factor_mismatch")
        if run.get("runWarnings"):
            caveats.add(f"{side}_lab_run_warnings")
        perf = cats.get("performance")
        score = _num(perf.get("score"), 1.0) if type(perf) is dict else None
        if score is not None:
            buckets["score"].append(score * 100.0)
        for m, aid in LAB_AUDITS.items():
            a = audits.get(aid)
            if type(a) is dict and a.get("scoreDisplayMode") not in (
                "error",
                "notApplicable",
                "informative",
                "manual",
            ):
                val = _num(a.get("numericValue"))
                if val is not None:
                    buckets[m].append(val)
    valid = max((len(v) for v in buckets.values()), default=0)
    if valid == 0:
        caveats.add(f"{side}_lab_all_failed")
    elif errors:
        caveats.add(f"{side}_lab_partial_error")
    if 0 < valid < min_runs:
        caveats.add(f"{side}_lab_low_runs")
    out = {"runs": len(runs), "valid_runs": valid, "errors": errors}
    for k, vals in buckets.items():
        out[k] = _rnd(k, float(statistics.median(vals))) if vals else None
        if valid > 0 and out[k] is None:
            caveats.add(f"{side}_lab_{k}_missing")
    return out


def _parse_field(raw, samples, url, ff, side, min_samples, caveats):
    if samples is not None and (type(samples) is not int or samples < 0):
        raise ValueError("invalid field_samples")
    if raw is None:
        caveats.add(f"{side}_field_missing")
        return None
    if type(raw) is not dict:
        raise ValueError("crux must be object")
    empty = {k: None for k in FIELD_METRICS} | {
        "scope": None,
        "collection_period": None,
        "sample_count": samples,
    }
    if "error" in raw:
        err = raw["error"] if type(raw["error"]) is dict else {}
        label = (
            "crux_not_found"
            if err.get("status") == "NOT_FOUND" or err.get("code") == 404
            else "crux_error"
        )
        caveats.add(f"{side}_{label}")
        return empty | {"error": label}
    rec = raw.get("record")
    if type(rec) is not dict:
        caveats.add(f"{side}_crux_invalid")
        return empty | {"error": "crux_invalid"}
    key = rec.get("key") if type(rec.get("key")) is dict else {}
    scope = "url" if "url" in key else ("origin" if "origin" in key else None)
    if scope != "url":
        caveats.add(
            f"{side}_field_origin_fallback" if scope == "origin" else f"{side}_field_scope_unknown"
        )
    if "url" in key:
        det = raw.get("urlNormalizationDetails")
        det_url = det.get("normalizedUrl") if type(det) is dict else None
        if url not in (_clean_url(key["url"], False), _clean_url(det_url, False)):
            caveats.add(f"{side}_field_url_mismatch")
    if key.get("formFactor") is not None and _norm_ff(key["formFactor"], False) != ff:
        caveats.add(f"{side}_field_form_factor_mismatch")
    metrics = rec.get("metrics") if type(rec.get("metrics")) is dict else {}
    out = {}
    for k, name in FIELD_METRICS.items():
        m_obj = metrics.get(name)
        pct = m_obj.get("percentiles") if type(m_obj) is dict else None
        val = _num(pct.get("p75"), allow_str=(k == "cls")) if type(pct) is dict else None
        out[k] = _rnd(k, val) if val is not None else None
        if out[k] is None:
            caveats.add(f"{side}_field_{k}_missing")
    if samples is not None and samples < min_samples:
        caveats.add(f"{side}_field_low_sample")
    cp = rec.get("collectionPeriod") if type(rec.get("collectionPeriod")) is dict else {}
    period = {"first": _iso_date(cp.get("firstDate")), "last": _iso_date(cp.get("lastDate"))}
    return out | {
        "scope": scope,
        "collection_period": period if any(period.values()) else None,
        "sample_count": samples,
        "error": None,
    }


def _check(source, metric, b_val, c_val, limit, tol, findings, deltas, higher=False, scope=None):
    extra = {"scope": scope} if scope is not None else {}
    if (
        c_val is not None
        and limit is not None
        and round((limit - c_val) if higher else (c_val - limit), 6) > 0
    ):
        findings.append(
            {
                "source": source,
                "kind": "budget",
                "metric": metric,
                "base": None,
                "current": c_val,
                "delta": None,
                "limit": limit,
                **extra,
            }
        )
    if b_val is not None and c_val is not None:
        delta = _rnd(metric, c_val - b_val)
        deltas[metric] = delta
        if round((b_val - c_val) if higher else (c_val - b_val), 6) > tol:
            findings.append(
                {
                    "source": source,
                    "kind": "regression",
                    "metric": metric,
                    "base": b_val,
                    "current": c_val,
                    "delta": delta,
                    "limit": tol,
                    **extra,
                }
            )


def _evaluate(base_lab, cur_lab, base_fld, cur_fld, budget, thresh, require_lab, caveats):
    deltas, findings = {"lab": {}, "field": {}}, []
    if (cur_lab is None and require_lab) or (cur_lab is not None and cur_lab["valid_runs"] == 0):
        findings.append(
            {
                "source": "lab",
                "kind": "error",
                "metric": "report",
                "base": None,
                "current": None,
                "delta": None,
                "limit": None,
                "detail": "lab_missing" if cur_lab is None else "lab_all_failed",
            }
        )
    if cur_lab is not None:
        bl = base_lab or {}
        _check(
            "lab",
            "score",
            bl.get("score"),
            cur_lab["score"],
            budget["lab"]["score_min"],
            thresh["lab"]["score_drop"],
            findings,
            deltas["lab"],
            True,
        )
        for m in LAB_AUDITS:
            _check(
                "lab",
                m,
                bl.get(m),
                cur_lab[m],
                budget["lab"][m],
                thresh["lab"][m],
                findings,
                deltas["lab"],
            )
    if cur_fld is not None and cur_fld["error"] is None:
        cmp_base = base_fld if (base_fld and base_fld["error"] is None) else None
        if cmp_base and cmp_base["scope"] != cur_fld["scope"]:
            caveats.add("field_scope_mismatch")
            cmp_base = None
        for m in FIELD_METRICS:
            _check(
                "field",
                m,
                cmp_base[m] if cmp_base else None,
                cur_fld[m],
                budget["field"][m],
                thresh["field"][m],
                findings,
                deltas["field"],
                scope=cur_fld["scope"],
            )
    return deltas, findings


def performance(data):
    """Evaluate base/current Lighthouse and CrUX exports against per-template budgets."""
    if type(data) is not dict:
        raise ValueError("input must be object")
    commit, mode = data.get("commit"), data.get("mode", "strict")
    if commit is not None and (type(commit) is not str or not re.fullmatch(r"[0-9a-f]{7,64}", commit)):
        raise ValueError("invalid commit")
    min_runs, min_samples, require_lab = (
        data.get("min_lab_runs", 3),
        data.get("min_field_samples", 100),
        data.get("require_lab", False),
    )
    if (
        mode not in ("strict", "advisory")
        or type(min_runs) is not int
        or min_runs < 1
        or type(min_samples) is not int
        or min_samples < 1
        or type(require_lab) is not bool
    ):
        raise ValueError("invalid gate option")
    raw_budgets = data.get("budgets", {})
    if type(raw_budgets) is not dict:
        raise ValueError("budgets must be object")
    default_budget = _merge_rules(DEFAULT_BUDGETS, raw_budgets.get("default"), B_SCHEMA, True)
    budgets = {"default": default_budget}
    for tpl, spec in raw_budgets.items():
        if type(tpl) is not str or not _NAME_RE.fullmatch(tpl):
            raise ValueError("invalid template name")
        if tpl != "default":
            budgets[tpl] = _merge_rules(default_budget, spec, B_SCHEMA, True)
    thresholds = _merge_rules(DEFAULT_THRESHOLDS, data.get("thresholds"), T_SCHEMA, False)
    raw_entries = data.get("entries")
    if type(raw_entries) is not list or not raw_entries or len(raw_entries) > 500:
        raise ValueError("entries must be non-empty list (<=500)")
    seen, results, reasons = set(), [], set()
    counts = dict(
        lab_budget_failures=0,
        field_budget_failures=0,
        lab_regressions=0,
        field_regressions=0,
        lab_errors=0,
        entries_with_caveats=0,
    )
    for item in raw_entries:
        if type(item) is not dict:
            raise ValueError("entry must be object")
        url, ff, tpl = (
            _clean_url(item["url"]),
            _norm_ff(item["form_factor"]),
            item.get("template", "default"),
        )
        if (url, ff) in seen or type(tpl) is not str or not _NAME_RE.fullmatch(tpl):
            raise ValueError("duplicate entry or invalid template")
        seen.add((url, ff))
        base, cur = ({} if item.get(k) is None else item[k] for k in ("base", "current"))
        if type(base) is not dict or type(cur) is not dict:
            raise ValueError("base/current must be object")
        caveats, budget = set(), budgets.get(tpl, default_budget)
        base_lab = _parse_lab(base.get("lighthouse"), url, ff, "base", min_runs, caveats)
        cur_lab = _parse_lab(cur.get("lighthouse"), url, ff, "current", min_runs, caveats)
        base_fld = _parse_field(
            base.get("crux"), base.get("field_samples"), url, ff, "base", min_samples, caveats
        )
        cur_fld = _parse_field(
            cur.get("crux"), cur.get("field_samples"), url, ff, "current", min_samples, caveats
        )
        deltas, findings = _evaluate(
            base_lab, cur_lab, base_fld, cur_fld, budget, thresholds, require_lab, caveats
        )
        for f in findings:
            k = (
                "lab_errors"
                if f["kind"] == "error"
                else f"{f['source']}_{'budget_failures' if f['kind'] == 'budget' else 'regressions'}"
            )
            counts[k] += 1
            reasons.add(k)
        counts["entries_with_caveats"] += int(bool(caveats))
        has_cur = bool(
            (cur_lab and cur_lab["valid_runs"] > 0) or (cur_fld and cur_fld["error"] is None)
        )
        results.append(
            {
                "url": url,
                "form_factor": ff,
                "template": tpl,
                "status": "fail" if findings else ("pass" if has_cur else "incomplete"),
                "base": {"lab": base_lab, "field": base_fld},
                "current": {"lab": cur_lab, "field": cur_fld},
                "deltas": deltas,
                "budgets": budget,
                "findings": findings,
                "caveats": sorted(caveats),
            }
        )
    would_block = sum(len(r["findings"]) for r in results)
    blocking = 0 if mode == "advisory" else would_block
    overall = (
        "fail"
        if would_block
        else ("incomplete" if any(r["status"] == "incomplete" for r in results) else "pass")
    )
    return {
        "commit": commit,
        "mode": mode,
        "status": overall,
        "blocking": blocking,
        "gate": {
            "passed": blocking == 0,
            "exit_code": 1 if blocking else 0,
            "mode": mode,
            "blocking": blocking,
            "would_block": would_block,
            "reasons": sorted(reasons),
        },
        "summary": {"entries": len(results), **counts},
        "budgets": budgets,
        "thresholds": thresholds,
        "entries": results,
        "limitations": LIMITATIONS,
    }
