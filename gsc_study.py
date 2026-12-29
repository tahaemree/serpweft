"""Persistent pre-registered SEO study CLI and pure evaluation helpers.

All comparisons are observational only and never establish causality.
"""

from __future__ import annotations

import argparse
from datetime import date, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import statistics
import sys
from urllib.parse import urlsplit

import gsc_ops
from gsc_page import page_in_property
from gsc_verify import normalize_url

SCHEMA_VERSION = 1
HORIZONS = (7, 14, 28)
PRIMARY_METRICS = ("absolute", "relative")
DEVICES = ("desktop", "mobile", "tablet", "all")
SEARCH_TYPES = ("web", "image", "video", "news")
BOOTSTRAP_SEED = 42
BOOTSTRAP_RESAMPLES = 2000
STUDY_MAX_BYTES = 512 * 1024
EVAL_MAX_BYTES = 1024 * 1024
MAX_PAIRS = 1000
MAX_CLICKS = 10**12

ID_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
COMMIT_RE = re.compile(r"[0-9a-f]{7,64}")
LOCALE_RE = re.compile(r"[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8})*")
TEMPLATE_RE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,79}")
DOMAIN_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+")
LABEL_RE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:-]{0,63}")
DIGEST_RE = re.compile(r"[0-9a-f]{64}")

STUDY_REQUIRED_KEYS = {
    "schema",
    "id",
    "site_url",
    "locale",
    "device",
    "template",
    "search_type",
    "commit",
    "primary_metric",
    "registered_on",
    "deployed_on",
    "horizon_days",
    "pairs",
}
STUDY_OPTIONAL_KEYS = {"rollback_of", "note", "power_plan", "clusters"}
STUDY_ALL_KEYS = STUDY_REQUIRED_KEYS | STUDY_OPTIONAL_KEYS | {"digest"}

DISCLAIMER = (
    "Observational paired comparison only. This report cannot establish causality; "
    "shared shocks, seasonality, selection bias, and correlated pages can invalidate "
    "intervals. Do not pool overlapping follow-ups as independent studies."
)


def _is_int(value) -> bool:
    return type(value) is int


def _is_real(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _parse_iso_date(value, field: str) -> date:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO date string (YYYY-MM-DD)")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field} must be a valid ISO date (YYYY-MM-DD)") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"{field} must use canonical YYYY-MM-DD format")
    return parsed


def _valid_site_url(site_url) -> bool:
    if not isinstance(site_url, str) or not site_url or any(ch.isspace() for ch in site_url):
        return False
    if site_url.startswith("sc-domain:"):
        domain = site_url.removeprefix("sc-domain:")
        return bool(DOMAIN_RE.fullmatch(domain))
    parsed = urlsplit(site_url)
    return (
        parsed.scheme in ("http", "https")
        and bool(parsed.hostname)
        and parsed.username is None
        and not parsed.query
        and not parsed.fragment
        and "\\" not in site_url
    )


def _clean_text(value, field: str, max_len: int = 500) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or not value.isprintable()
        or len(value) > max_len
        or "<" in value
        or ">" in value
    ):
        raise ValueError(f"{field} must be short printable text without angle brackets")
    return value


def _optimal_controls(costs):
    """Rectangular Hungarian assignment. A skipped pair costs more than all valid edges together."""
    if not costs or not costs[0]:
        return {}
    n, m = len(costs), len(costs[0])
    if n > m:
        transposed=_optimal_controls(list(zip(*costs)))
        return {i:j for j,i in transposed.items()}
    u, v = [0.0]*(n+1), [0.0]*(m+1)
    owner, prev = [0]*(m+1), [0]*(m+1)
    for index in range(1,n+1):
        owner[0]=index
        j=0
        slack=[float("inf")]*(m+1)
        used=[False]*(m+1)
        while owner[j]:
            used[j]=True
            i=owner[j]
            delta=float("inf")
            for k in range(1,m+1):
                if used[k]:
                    continue
                value=costs[i-1][k-1]
                gap=(n+1 if value is None else value)-u[i]-v[k]
                if gap<slack[k]:
                    slack[k],prev[k]=gap,j
                if slack[k]<delta or (slack[k]==delta and not owner[k]):
                    delta,next_j=slack[k],k
            for k in range(m+1):
                if used[k]:
                    u[owner[k]]+=delta
                    v[k]-=delta
                else:
                    slack[k]-=delta
            j=next_j
        while j:
            owner[j]=owner[prev[j]]
            j=prev[j]
    return {i-1:j-1 for j,i in enumerate(owner) if j and i and costs[i-1][j-1] is not None}


def match_controls(data):
    """Optimal pre-period matching. No outcome observations enter this step."""
    site = data["site_url"]
    end = _parse_iso_date(data["baseline_end"],"baseline_end")
    rows = data["pages"]
    if not _valid_site_url(site) or not isinstance(rows,list) or not 1 <= len(rows) <= 1000:
        raise ValueError("Invalid matching sample")
    groups = {"treatment":[], "control":[]}
    excluded = []
    seen = set()
    for row in rows:
        url, role = row["url"], row["role"]
        values = row["weekly_clicks"]
        key = normalize_url(url)
        if (role not in groups or key in seen or not page_in_property(site,url)
                or "?" in url or "#" in url or not isinstance(values,list)
                or len(values)!=4 or any(not _is_int(v) or not 0<=v<=10**12 for v in values)
                or row["device"] not in ("desktop","mobile","tablet")
                or not re.fullmatch("[A-Z]{2,3}",row["country"])
                or type(row["branded"]) is not bool):
            raise ValueError("Invalid matching row")
        seen.add(key)
        flags = [name for name in ("overlap","algorithm_update","prior_decline") if row.get(name,False) is not False]
        if sum(values)<40:
            flags.append("low_volume")
        if flags:
            excluded.append(dict(url=url,reasons=flags))
            continue
        segment=(row["device"],row["country"],row["branded"])
        groups[role].append((url,segment,values))
    pairs, distances = [], []
    treatment=sorted(groups["treatment"])
    controls=sorted(groups["control"])
    costs=[]
    for url,segment,counts in treatment:
        row=[]
        for other,group,baseline in controls:
            distance=sum(abs(a-b) for a,b in zip(counts,baseline))/sum(counts)
            row.append(distance if group==segment and distance<=0.2 else None)
        costs.append(row)
    assignment=_optimal_controls(costs)
    for i,(url,_,_) in enumerate(treatment):
        if i not in assignment:
            excluded.append(dict(url=url,reasons=["no_comparable_control"]))
            continue
        j=assignment[i]
        pairs.append([url,controls[j][0]])
        distances.append(round(costs[i][j],4))
    excluded.sort(key=lambda item:item["url"])
    return dict(site_url=site,baseline_end=end.isoformat(),pairs=_validate_pairs(pairs,site) if pairs else [],
                distances=distances,excluded=excluded,
                status="review_power" if len(pairs)>=5 else "insufficient_pairs")


def _validate_pairs(pairs, site_url: str) -> list[list[str]]:
    if not isinstance(pairs, list) or not pairs or len(pairs) > MAX_PAIRS:
        raise ValueError(f"pairs must be a non-empty list of up to {MAX_PAIRS} [treatment, control] pairs")
    seen_raw: set[str] = set()
    seen_norm: set[str] = set()
    validated: list[list[str]] = []
    for pair in pairs:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError("each pair must contain exactly [treatment_url, control_url]")
        out: list[str] = []
        for url in pair:
            if not isinstance(url, str) or not url or "?" in url or "#" in url or any(ch.isspace() for ch in url):
                raise ValueError("pair URLs must be exact strings without query, fragment, or whitespace")
            if not page_in_property(site_url, url):
                raise ValueError(f"URL is outside registered site_url property: {url}")
            norm = normalize_url(url)
            if url in seen_raw or norm in seen_norm:
                raise ValueError(f"duplicate URL in pairs: {url}")
            seen_raw.add(url)
            seen_norm.add(norm)
            out.append(url)
        validated.append(out)
    return validated


def _validate_power_plan(plan) -> dict:
    if not isinstance(plan, dict):
        raise ValueError("power_plan must be an object")
    allowed = {"alpha", "power", "assumed_sd", "target_mde", "baseline_clicks"}
    extra = set(plan) - allowed
    if extra:
        raise ValueError(f"unexpected power_plan fields: {sorted(extra)}")
    alpha = plan.get("alpha", 0.05)
    power = plan.get("power", 0.80)
    if not _is_real(alpha) or not 0 < alpha < 1:
        raise ValueError("power_plan.alpha must be strictly between 0 and 1")
    if not _is_real(power) or not 0 < power < 1:
        raise ValueError("power_plan.power must be strictly between 0 and 1")
    out: dict = {"alpha": float(alpha), "power": float(power)}
    if "assumed_sd" in plan:
        sd = plan["assumed_sd"]
        if not _is_real(sd) or sd < 0:
            raise ValueError("power_plan.assumed_sd must be a non-negative finite number")
        out["assumed_sd"] = float(sd)
    if "target_mde" in plan:
        mde = plan["target_mde"]
        if not _is_real(mde) or mde <= 0:
            raise ValueError("power_plan.target_mde must be a positive finite number")
        out["target_mde"] = float(mde)
    if "baseline_clicks" in plan:
        base = plan["baseline_clicks"]
        if not _is_real(base) or base <= 0:
            raise ValueError("power_plan.baseline_clicks must be a positive finite number")
        out["baseline_clicks"] = float(base)
    return out


def canonical_digest(payload: dict) -> str:
    """Compute canonical SHA-256 hex digest for a JSON-serializable object."""
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def window_dates(deployed_on: str, horizon_days: int) -> dict:
    """Return consecutive equal pre1, pre2, and post date windows excluding launch day."""
    deployed = _parse_iso_date(deployed_on, "deployed_on")
    if not _is_int(horizon_days) or horizon_days not in HORIZONS:
        raise ValueError("horizon_days must be 7, 14, or 28")
    h = horizon_days
    return {
        "launch_day_excluded": deployed.isoformat(),
        "pre1": [
            (deployed - timedelta(days=2 * h)).isoformat(),
            (deployed - timedelta(days=h + 1)).isoformat(),
        ],
        "pre2": [
            (deployed - timedelta(days=h)).isoformat(),
            (deployed - timedelta(days=1)).isoformat(),
        ],
        "post": [
            (deployed + timedelta(days=1)).isoformat(),
            (deployed + timedelta(days=h)).isoformat(),
        ],
    }


def _build_payload(data: dict, registered_on: str | None = None) -> dict:
    if not isinstance(data, dict):
        raise ValueError("study input must be a JSON object")
    allowed = (STUDY_REQUIRED_KEYS - {"schema", "registered_on", "search_type"}) | {
        "search_type",
        "registered_on",
        *STUDY_OPTIONAL_KEYS,
    }
    extra = set(data) - allowed
    if extra:
        raise ValueError(f"unexpected study fields: {sorted(extra)}")
    missing = (STUDY_REQUIRED_KEYS - {"schema", "registered_on", "search_type"}) - set(data)
    if missing:
        raise ValueError(f"missing required study fields: {sorted(missing)}")

    study_id = data["id"]
    if not isinstance(study_id, str) or not ID_RE.fullmatch(study_id):
        raise ValueError("id must match [a-z0-9][a-z0-9_-]{0,63}")

    site_url = data["site_url"]
    if not _valid_site_url(site_url):
        raise ValueError("site_url must be an exact sc-domain: or http(s) property prefix")

    locale = data["locale"]
    if not isinstance(locale, str) or not LOCALE_RE.fullmatch(locale):
        raise ValueError("locale must be a single BCP-47-like tag such as en or en-US")

    device = data["device"]
    if not isinstance(device, str) or device not in DEVICES:
        raise ValueError(f"device must be one of {DEVICES}")

    template = data["template"]
    if not isinstance(template, str) or not TEMPLATE_RE.fullmatch(template):
        raise ValueError("template must be a single non-empty family identifier")

    search_type = data.get("search_type", "web")
    if not isinstance(search_type, str) or search_type not in SEARCH_TYPES:
        raise ValueError(f"search_type must be one of {SEARCH_TYPES}")

    commit = data["commit"]
    if not isinstance(commit, str) or not COMMIT_RE.fullmatch(commit):
        raise ValueError("commit must be 7-64 lowercase hex characters")

    primary_metric = data["primary_metric"]
    if not isinstance(primary_metric, str) or primary_metric not in PRIMARY_METRICS:
        raise ValueError(f"primary_metric must be one of {PRIMARY_METRICS}")

    horizon_days = data["horizon_days"]
    if not _is_int(horizon_days) or horizon_days not in HORIZONS:
        raise ValueError("horizon_days must be 7, 14, or 28")

    deployed_date = _parse_iso_date(data["deployed_on"], "deployed_on")
    reg_value = registered_on if registered_on is not None else data.get("registered_on", date.today().isoformat())
    reg_date = _parse_iso_date(reg_value, "registered_on")
    if reg_date > deployed_date:
        raise ValueError("study must be registered before or on deployed_on (no post-deployment registration)")

    pairs = _validate_pairs(data["pairs"], site_url)

    payload: dict = {
        "schema": SCHEMA_VERSION,
        "id": study_id,
        "site_url": site_url,
        "locale": locale,
        "device": device,
        "template": template,
        "search_type": search_type,
        "commit": commit,
        "primary_metric": primary_metric,
        "registered_on": reg_date.isoformat(),
        "deployed_on": deployed_date.isoformat(),
        "horizon_days": horizon_days,
        "pairs": pairs,
    }

    if "rollback_of" in data and data["rollback_of"] is not None:
        rb = data["rollback_of"]
        if not isinstance(rb, str) or not ID_RE.fullmatch(rb) or rb == study_id:
            raise ValueError("rollback_of must be another valid study id")
        payload["rollback_of"] = rb

    if "note" in data and data["note"] is not None:
        payload["note"] = _clean_text(data["note"], "note", max_len=500)

    if "power_plan" in data and data["power_plan"] is not None:
        payload["power_plan"] = _validate_power_plan(data["power_plan"])

    clusters=data.get("clusters")
    if clusters is not None:
        if (not isinstance(clusters,dict) or set(clusters)!={url for pair in pairs for url in pair}
                or any(not isinstance(k,str) or not re.fullmatch("[a-zA-Z0-9_.-]{1,80}",k)
                       for k in clusters.values())
                or any(clusters[a]!=clusters[b] for a,b in pairs)):
            raise ValueError("Assign every complete pair to a common cluster")
        payload["clusters"] = dict(clusters)
    return payload


def build_study(data: dict, *, registered_on: str | None = None) -> dict:
    """Validate and freeze a pre-deployment study definition with canonical SHA-256 digest."""
    payload = _build_payload(data, registered_on=registered_on)
    digest = canonical_digest(payload)
    return {**payload, "digest": digest}


def verify_study(record: dict, expected_id: str | None = None) -> dict:
    """Verify schema, invariants, and immutable SHA-256 digest of a stored study."""
    if not isinstance(record, dict):
        raise ValueError("study record must be a JSON object")
    extra = set(record) - STUDY_ALL_KEYS
    if extra:
        raise ValueError(f"unexpected study record fields: {sorted(extra)}")
    missing = (STUDY_REQUIRED_KEYS | {"digest"}) - set(record)
    if missing:
        raise ValueError(f"missing study record fields: {sorted(missing)}")
    if record["schema"] != SCHEMA_VERSION or not _is_int(record["schema"]):
        raise ValueError("unsupported study schema version")
    stored_digest = record["digest"]
    if not isinstance(stored_digest, str) or not DIGEST_RE.fullmatch(stored_digest):
        raise ValueError("invalid study digest format")

    payload_input = {k: v for k, v in record.items() if k not in {"schema", "digest"}}
    rebuilt = _build_payload(payload_input, registered_on=record["registered_on"])
    recomputed = canonical_digest(rebuilt)
    if recomputed != stored_digest:
        raise ValueError("study digest mismatch: record may have been edited after registration")
    if expected_id is not None and rebuilt["id"] != expected_id:
        raise ValueError("study id mismatch")
    return {**rebuilt, "digest": stored_digest}


def _bootstrap_ci(values: list[float], *, seed: int = BOOTSTRAP_SEED, resamples: int = BOOTSTRAP_RESAMPLES, family: int = 1) -> tuple[float, float]:
    rng = random.Random(seed)
    n = len(values)
    samples = sorted(statistics.mean(rng.choices(values, k=n)) for _ in range(resamples))
    tail = max(1, resamples // (40 * family))
    # Preserve the historical primary interval and round family bounds outward.
    upper = resamples - tail - (1 if family == 1 else 0)
    return samples[tail - 1], samples[upper]


def _excludes_zero(low: float, high: float) -> bool:
    return low > 0 or high < 0


def _sign_label(value: float) -> str:
    if value > 0:
        return "positive"
    if value < 0:
        return "negative"
    return "zero"


def power_guidance(
    *,
    pairs: int | None = None,
    sd: float | None = None,
    mde: float | None = None,
    alpha: float = 0.05,
    power: float = 0.80,
    baseline_clicks: float | None = None,
    metric: str = "absolute",
) -> dict:
    """Two-sided normal-approximation sample size, MDE, and power guidance.

    Heuristic only: assumes independent pairs and roughly symmetric differences.
    """
    if metric not in PRIMARY_METRICS:
        raise ValueError(f"metric must be one of {PRIMARY_METRICS}")
    if not _is_real(alpha) or not 0 < alpha < 1:
        raise ValueError("alpha must be strictly between 0 and 1")
    if not _is_real(power) or not 0 < power < 1:
        raise ValueError("power must be strictly between 0 and 1")
    if pairs is not None and (not _is_int(pairs) or pairs < 1):
        raise ValueError("pairs must be a positive integer")
    if sd is not None and (not _is_real(sd) or sd < 0):
        raise ValueError("sd must be a non-negative finite number")
    if mde is not None and (not _is_real(mde) or mde <= 0):
        raise ValueError("mde must be a positive finite number")
    if baseline_clicks is not None and (not _is_real(baseline_clicks) or baseline_clicks <= 0):
        raise ValueError("baseline_clicks must be a positive finite number")

    norm = statistics.NormalDist()
    z_alpha = norm.inv_cdf(1.0 - alpha / 2.0)
    z_beta = norm.inv_cdf(power)
    multiplier = z_alpha + z_beta

    result: dict = {
        "metric": metric,
        "alpha": float(alpha),
        "power": float(power),
        "pairs": pairs,
        "sd": float(sd) if sd is not None else None,
        "target_mde": float(mde) if mde is not None else None,
        "baseline_clicks": float(baseline_clicks) if baseline_clicks is not None else None,
        "mde": None,
        "required_pairs": None,
        "achieved_power": None,
        "underpowered": None,
        "note": (
            "Heuristic two-sided normal approximation assuming independent pairs; "
            "correlated pages, seasonality, and heavy tails require larger samples."
        ),
    }

    if pairs is not None and sd is not None:
        computed_mde = 0.0 if sd == 0 else multiplier * sd / math.sqrt(pairs)
        result["mde"] = computed_mde
        if metric == "absolute" and baseline_clicks is not None:
            result["mde_relative_to_baseline"] = computed_mde / baseline_clicks
        elif metric == "relative" and baseline_clicks is not None:
            result["mde_clicks_at_baseline"] = computed_mde * baseline_clicks

    if mde is not None and sd is not None:
        if sd == 0:
            req = 1
        else:
            req = max(1, math.ceil((multiplier * sd / mde) ** 2))
        result["required_pairs"] = req
        if pairs is not None:
            result["underpowered"] = pairs < req
            if sd == 0:
                result["achieved_power"] = 1.0
            else:
                noncentrality = mde * math.sqrt(pairs) / sd
                # Two-sided power approximation.
                result["achieved_power"] = (
                    1.0 - norm.cdf(z_alpha - noncentrality) + norm.cdf(-z_alpha - noncentrality)
                )
    elif pairs is not None:
        result["underpowered"] = pairs < 10

    if pairs is not None and pairs < 10:
        result["underpowered"] = True

    return result


def _validate_window_row(row) -> tuple[int, int, int] | None:
    if not row or not isinstance(row, (list, tuple)) or len(row) != 3 or None in row:
        return None
    if any(not _is_int(x) or not 0 <= x <= MAX_CLICKS for x in row):
        raise ValueError("window click counts must be non-negative integers <= 10^12")
    return (row[0], row[1], row[2])


def _pair_diffs(pairs: list[list[str]], pages: dict, metric: str) -> tuple[list[float], list[list[str]], bool]:
    """Compute complete paired differences for 'absolute' or 'relative' metric."""
    diffs: list[float] = []
    used_pairs: list[list[str]] = []
    zero_baseline = False
    for treat, ctrl in pairs:
        t_row = _validate_window_row(pages.get(treat))
        c_row = _validate_window_row(pages.get(ctrl))
        if t_row is None or c_row is None:
            continue
        _, tb, tc = t_row
        _, cb, cc = c_row
        if metric == "absolute":
            diffs.append(float((tc - tb) - (cc - cb)))
            used_pairs.append([treat, ctrl])
        else:
            if tb == 0 or cb == 0:
                zero_baseline = True
                continue
            diffs.append(((tc - tb) * cb - (cc - cb) * tb) / (tb * cb))
            used_pairs.append([treat, ctrl])
    return diffs, used_pairs, zero_baseline


def _evaluate_placebo_period(label: str, pairs: list[list[str]], pages: dict, metric: str) -> dict:
    if not isinstance(pages, dict):
        raise ValueError(f"placebo period '{label}' pages must be an object")
    diffs: list[float] = []
    missing = 0
    zero_base = False
    for treat, ctrl in pairs:
        t_row = _validate_window_row(pages.get(treat))
        c_row = _validate_window_row(pages.get(ctrl))
        if t_row is None or c_row is None:
            missing += 1
            continue
        ta, tb, _ = t_row
        ca, cb, _ = c_row
        if metric == "absolute":
            diffs.append(float((tb - ta) - (cb - ca)))
        else:
            if ta == 0 or ca == 0:
                zero_base = True
                continue
            diffs.append((tb - ta) / ta - (cb - ca) / ca)

    entry: dict = {
        "label": label,
        "pairs": len(diffs),
        "missing_pairs": missing,
        "zero_baseline": zero_base,
        "estimate": None,
        "bootstrap95": None,
        "status": "insufficient_pairs",
    }
    if missing > 0 or zero_base:
        entry["status"] = "incomplete"
    if not diffs:
        return entry
    entry["estimate"] = statistics.mean(diffs)
    if len(diffs) < 2:
        if entry["status"] != "incomplete":
            entry["status"] = "insufficient_pairs"
        return entry
    low, high = _bootstrap_ci(diffs)
    entry["bootstrap95"] = [low, high]
    if _excludes_zero(low, high):
        entry["status"] = "failed"
    elif entry["status"] != "incomplete":
        entry["status"] = "pass"
    return entry


def placebo_check(study: dict, pages: dict, extra_periods=(), *, pairs: list[list[str]] | None = None) -> dict:
    """Evaluate pre-deployment placebo periods (pre1->pre2 plus any extra historical periods)."""
    metric = study["primary_metric"]
    use_pairs = study["pairs"] if pairs is None else pairs
    periods = [_evaluate_placebo_period("pre1_to_pre2", use_pairs, pages, metric)]

    if not isinstance(extra_periods, (list, tuple)):
        raise ValueError("placebo_periods must be a list")
    seen_labels = {"pre1_to_pre2"}
    for idx, item in enumerate(extra_periods):
        if not isinstance(item, dict) or "pages" not in item:
            raise ValueError("each placebo period must be an object with a 'pages' mapping")
        label = item.get("label", f"placebo_{idx + 1}")
        if not isinstance(label, str) or not LABEL_RE.fullmatch(label):
            raise ValueError("placebo period label must match [a-zA-Z0-9][a-zA-Z0-9._:-]{0,63}")
        if label in seen_labels:
            raise ValueError(f"duplicate placebo period label: {label}")
        seen_labels.add(label)
        periods.append(_evaluate_placebo_period(label, use_pairs, item["pages"], metric))

    statuses = {p["status"] for p in periods}
    if "failed" in statuses:
        overall = "failed"
    elif "incomplete" in statuses:
        overall = "incomplete"
    elif "insufficient_pairs" in statuses:
        overall = "insufficient_pairs"
    else:
        overall = "pass"
    return {"status": overall, "periods": periods}


def _evaluate_metric(pairs: list[list[str]], pages: dict, metric: str, cohort_report: dict) -> dict:
    """Compute primary metric estimate, interval, and raw status (before placebo/rollback/sensitivity)."""
    if cohort_report["reasons"] and "metrics" not in cohort_report:
        return {
            "estimate": None,
            "bootstrap95": None,
            "status": "inconclusive",
            "reasons": list(cohort_report["reasons"]),
            "diffs": [],
            "used_pairs": [],
        }
    if metric == "absolute":
        diffs, used_pairs, _ = _pair_diffs(pairs, pages, "absolute")
        return {
            "estimate": cohort_report["clicks_per_pair"],
            "bootstrap95": list(cohort_report["bootstrap95"]),
            "status": cohort_report["status"],
            "reasons": list(cohort_report["reasons"]),
            "diffs": diffs,
            "used_pairs": used_pairs,
        }
    diffs, used_pairs, zero_base = _pair_diffs(pairs, pages, "relative")
    if zero_base or len(diffs) != len(pairs):
        return {
            "estimate": None,
            "bootstrap95": None,
            "status": "inconclusive",
            "reasons": ["low_volume"],
            "diffs": diffs,
            "used_pairs": used_pairs,
        }
    estimate = statistics.mean(diffs)
    low, high = _bootstrap_ci(diffs)
    if _excludes_zero(low, high):
        status = "positive" if estimate > 0 else "negative"
        reasons: list[str] = []
    else:
        status = "inconclusive"
        reasons = ["interval_includes_zero"]
    return {
        "estimate": estimate,
        "bootstrap95": [low, high],
        "status": status,
        "reasons": reasons,
        "diffs": diffs,
        "used_pairs": used_pairs,
    }


def sensitivity_analysis(
    pairs: list[list[str]],
    pages: dict,
    primary_metric: str,
    *,
    all_pairs_result: dict | None = None,
    clean_pairs_result: dict | None = None,
) -> dict:
    """Run leave-one-out, trimmed-mean, median, sign-count, cross-metric, and confounding checks."""
    diffs, used_pairs, _ = _pair_diffs(pairs, pages, primary_metric)
    n = len(diffs)
    result: dict = {
        "available": n > 0,
        "pairs": n,
        "median": None,
        "trimmed_mean": None,
        "trimmed_count_per_side": 0,
        "sign_counts": {"positive": 0, "negative": 0, "zero": 0},
        "leave_one_out": None,
        "cross_metric_aligned": None,
        "confounded_comparison": None,
        "unstable": False,
        "notes": [],
    }
    if n == 0:
        return result

    full_mean = statistics.mean(diffs)
    full_sign = _sign_label(full_mean)
    median_val = statistics.median(diffs)
    result["median"] = median_val
    result["sign_counts"] = {
        "positive": sum(1 for d in diffs if d > 0),
        "negative": sum(1 for d in diffs if d < 0),
        "zero": sum(1 for d in diffs if d == 0),
    }

    if n >= 10:
        k = max(1, n // 10)
        trimmed = sorted(diffs)[k:-k]
        result["trimmed_count_per_side"] = k
        result["trimmed_mean"] = statistics.mean(trimmed)
        if full_sign != "zero" and _sign_label(result["trimmed_mean"]) != full_sign:
            result["notes"].append("trimmed_mean_sign_differs")

    if full_sign != "zero" and _sign_label(median_val) != full_sign:
        result["notes"].append("median_sign_differs")

    if n >= 2:
        total = sum(diffs)
        loo_values = [(total - d) / (n - 1) for d in diffs]
        loo_min = min(loo_values)
        loo_max = max(loo_values)
        sign_flips = full_sign != "zero" and any(_sign_label(v) != full_sign for v in loo_values)
        max_idx = max(range(n), key=lambda i: abs(loo_values[i] - full_mean))
        result["leave_one_out"] = {
            "min": loo_min,
            "max": loo_max,
            "sign_flips": sign_flips,
            "most_influential_pair": used_pairs[max_idx],
        }
        if sign_flips:
            result["unstable"] = True
            result["notes"].append("leave_one_out_sign_flip")

    alt_metric = "relative" if primary_metric == "absolute" else "absolute"
    alt_diffs, _, _ = _pair_diffs(pairs, pages, alt_metric)
    if len(alt_diffs) == n and n > 0:
        alt_mean = statistics.mean(alt_diffs)
        aligned = _sign_label(alt_mean) == full_sign
        result["cross_metric_aligned"] = aligned
        if not aligned:
            result["notes"].append("cross_metric_direction_differs")

    if all_pairs_result is not None and clean_pairs_result is not None:
        changes_status = all_pairs_result["status"] != clean_pairs_result["status"]
        result["confounded_comparison"] = {
            "all_pairs_estimate": all_pairs_result["estimate"],
            "all_pairs_status": all_pairs_result["status"],
            "clean_pairs_estimate": clean_pairs_result["estimate"],
            "clean_pairs_status": clean_pairs_result["status"],
            "changes_status": changes_status,
        }
        if changes_status:
            result["unstable"] = True
            result["notes"].append("confounded_exclusion_changes_status")

    return result


def _check_rollbacks(study: dict, windows: dict, rollback_events=(), manual_rollback_on=None) -> dict:
    deployed = _parse_iso_date(study["deployed_on"], "deployed_on")
    post_end = _parse_iso_date(windows["post"][1], "post_end")
    events: list[dict] = []
    during_window = False
    post_window = False

    for ev in rollback_events:
        if not isinstance(ev, dict):
            raise ValueError("rollback event must be an object")
        ev_date = _parse_iso_date(ev["deployed_on"], "rollback.deployed_on")
        ev_entry = {
            "id": ev.get("id"),
            "commit": ev.get("commit"),
            "deployed_on": ev_date.isoformat(),
        }
        events.append(ev_entry)
        if deployed <= ev_date <= post_end:
            during_window = True
        elif ev_date > post_end:
            post_window = True

    if manual_rollback_on is not None:
        rb_date = _parse_iso_date(manual_rollback_on, "rollback_on")
        events.append({"id": None, "commit": None, "deployed_on": rb_date.isoformat()})
        if deployed <= rb_date <= post_end:
            during_window = True
        elif rb_date > post_end:
            post_window = True

    return {
        "detected": bool(events),
        "during_window": during_window,
        "post_window_rollback": post_window,
        "events": sorted(events, key=lambda e: (e["deployed_on"], str(e["id"] or ""))),
    }


def _validate_evaluation_link(study: dict, data: dict, expected_windows: dict) -> None:
    if not isinstance(data, dict):
        raise ValueError("evaluation data must be a JSON object")
    required = {"site_url", "locale", "device", "template", "commit", "days", "overlap", "pages"}
    missing = required - set(data)
    if missing:
        raise ValueError(f"missing required evaluation fields: {sorted(missing)}")

    if "study_id" in data and data["study_id"] != study["id"]:
        raise ValueError("evaluation study_id does not match registered study")
    if "study_digest" in data and data["study_digest"] != study["digest"]:
        raise ValueError("evaluation study_digest does not match registered study digest")

    for field in ("site_url", "locale", "device", "template", "commit"):
        if data[field] != study[field]:
            raise ValueError(f"mismatched {field}: expected {study[field]!r}, got {data[field]!r}")

    if "search_type" in data:
        if data["search_type"] != study["search_type"]:
            raise ValueError(
                f"mismatched search_type: expected {study['search_type']!r}, got {data['search_type']!r}"
            )
    elif study["search_type"] != "web":
        raise ValueError(
            f"missing search_type: study requires {study['search_type']!r}"
        )

    if not _is_int(data["days"]) or data["days"] != study["horizon_days"]:
        raise ValueError(
            f"mismatched horizon days: expected {study['horizon_days']}, got {data['days']!r}"
        )

    if data["overlap"] is not False:
        raise ValueError("overlap must be explicitly false (refusing overlapping or unknown overlap)")

    if "data_state" in data and data["data_state"] != "final":
        raise ValueError("data_state must be 'final' for settled evaluation")

    if not isinstance(data["pages"], dict):
        raise ValueError("pages must be an object mapping URL to [pre1, pre2, post] click counts")

    if "pairs" in data:
        if data["pairs"] != study["pairs"]:
            raise ValueError("evaluation pairs do not exactly match frozen registered pairs")

    if "as_of" in data:
        as_of = _parse_iso_date(data["as_of"], "as_of")
        post_end = _parse_iso_date(expected_windows["post"][1], "post_end")
        if as_of < post_end:
            raise ValueError("as_of is before the end of the registered post-deployment window")

    if "windows" in data:
        win = data["windows"]
        if not isinstance(win, dict):
            raise ValueError("windows must be an object")
        for key in ("pre1", "pre2", "post"):
            if key in win and list(win[key]) != expected_windows[key]:
                raise ValueError(
                    f"mismatched {key} window: expected {expected_windows[key]}, got {win[key]}"
                )


def evaluate_study(study: dict, data: dict, *, rollback_events=()) -> dict:
    """Evaluate aggregate data against a verified pre-registered study using gsc_ops.cohort."""
    verified = verify_study(study)
    windows = window_dates(verified["deployed_on"], verified["horizon_days"])
    _validate_evaluation_link(verified, data, windows)

    pages = data["pages"]
    frozen_pairs = verified["pairs"]
    registered_controls = {ctrl for _, ctrl in frozen_pairs}

    confounded_raw = data.get("confounded_controls", [])
    if not isinstance(confounded_raw, list) or any(not isinstance(u, str) for u in confounded_raw):
        raise ValueError("confounded_controls must be a list of registered control URLs")
    if len(confounded_raw) != len(set(confounded_raw)):
        raise ValueError("confounded_controls contains duplicate URLs")
    unknown_controls = [u for u in confounded_raw if u not in registered_controls]
    if unknown_controls:
        raise ValueError(f"confounded_controls must be registered control URLs: {unknown_controls}")
    confounded_note = None
    if "confounded_note" in data and data["confounded_note"] is not None:
        confounded_note = _clean_text(data["confounded_note"], "confounded_note", max_len=500)
    confounded_set = set(confounded_raw)
    clean_pairs = [p for p in frozen_pairs if p[1] not in confounded_set]
    excluded_pairs = [p for p in frozen_pairs if p[1] in confounded_set]

    reasons: set[str] = set()
    warnings: set[str] = set()
    if excluded_pairs:
        warnings.add("confounded_controls_excluded")

    all_cohort = gsc_ops.cohort(
        {
            "commit": verified["commit"],
            "days": verified["horizon_days"],
            "primary_metric": verified["primary_metric"],
            "overlap": False,
            "pairs": frozen_pairs,
            "pages": pages,
        }
    )
    all_primary = _evaluate_metric(frozen_pairs, pages, verified["primary_metric"], all_cohort)

    if not clean_pairs:
        cohort_report = {
            "commit": verified["commit"],
            "days": verified["horizon_days"],
            "pairs": 0,
            "status": "inconclusive",
            "reasons": ["no_clean_pairs"],
        }
        primary = {
            "estimate": None,
            "bootstrap95": None,
            "status": "inconclusive",
            "reasons": ["no_clean_pairs"],
            "diffs": [],
            "used_pairs": [],
        }
    elif excluded_pairs:
        cohort_report = gsc_ops.cohort(
            {
                "commit": verified["commit"],
                "days": verified["horizon_days"],
                "primary_metric": verified["primary_metric"],
                "overlap": False,
                "pairs": clean_pairs,
                "pages": pages,
            }
        )
        primary = _evaluate_metric(clean_pairs, pages, verified["primary_metric"], cohort_report)
    else:
        cohort_report = all_cohort
        primary = all_primary

    reasons.update(primary["reasons"])
    if cohort_report.get("sensitivity", {}).get("metrics_agree") is False:
        reasons.add("scale_sensitive")

    extra_placebo = data.get("placebo_periods", ())
    placebo = placebo_check(verified, pages, extra_placebo, pairs=clean_pairs or frozen_pairs)
    if placebo["status"] == "failed":
        reasons.add("placebo_failed")
    elif placebo["status"] == "incomplete":
        warnings.add("placebo_incomplete")

    rollback = _check_rollbacks(
        verified,
        windows,
        rollback_events=rollback_events,
        manual_rollback_on=data.get("rollback_on"),
    )
    if rollback["during_window"]:
        reasons.add("rolled_back")
    elif rollback["post_window_rollback"]:
        warnings.add("post_window_rollback")

    sens = sensitivity_analysis(
        clean_pairs,
        pages,
        verified["primary_metric"],
        all_pairs_result=all_primary if excluded_pairs else None,
        clean_pairs_result=primary if excluded_pairs else None,
    )
    if sens["unstable"]:
        reasons.add("sensitivity_unstable")
    for note in sens["notes"]:
        if note not in {"leave_one_out_sign_flip", "confounded_exclusion_changes_status"}:
            warnings.add(note)

    plan = verified.get("power_plan", {})
    obs_sd = statistics.stdev(primary["diffs"]) if len(primary["diffs"]) >= 2 else None
    pwr = power_guidance(
        pairs=len(primary["used_pairs"]) if primary["used_pairs"] else len(clean_pairs) or None,
        sd=obs_sd if obs_sd is not None else plan.get("assumed_sd"),
        mde=plan.get("target_mde"),
        alpha=plan.get("alpha", 0.05),
        power=plan.get("power", 0.80),
        baseline_clicks=plan.get("baseline_clicks"),
        metric=verified["primary_metric"],
    )
    if pwr.get("underpowered"):
        warnings.add("underpowered")

    final_status = "inconclusive" if reasons else primary["status"]

    return {
        "schema": SCHEMA_VERSION,
        "study_id": verified["id"],
        "study_digest": verified["digest"],
        "data_digest": canonical_digest(data),
        "site_url": verified["site_url"],
        "locale": verified["locale"],
        "device": verified["device"],
        "template": verified["template"],
        "search_type": verified["search_type"],
        "commit": verified["commit"],
        "horizon_days": verified["horizon_days"],
        "deployed_on": verified["deployed_on"],
        "windows": windows,
        "primary_metric": verified["primary_metric"],
        "status": final_status,
        "reasons": sorted(reasons),
        "warnings": sorted(warnings),
        "effect_per_pair": primary["estimate"],
        "bootstrap95": primary["bootstrap95"],
        "cohort": cohort_report,
        "placebo": placebo,
        "power": pwr,
        "confounded_controls": sorted(confounded_raw),
        "confounded_note": confounded_note,
        "excluded_pairs": excluded_pairs,
        "rollback": rollback,
        "sensitivity": sens,
        "causal_claim": False,
        "evidence_level": "observational_only",
        "disclaimer": DISCLAIMER,
    }


def resolve_store_dir(path: str | Path | None = None) -> Path:
    """Resolve an existing absolute private directory for study files."""
    raw = path if path is not None else (os.environ.get("GSC_STUDY_DIR") or os.environ.get("GSC_EXPERIMENTS_DIR", ""))
    folder = Path(raw)
    if not raw or not folder.is_absolute() or not folder.is_dir():
        raise ValueError("store directory must be an existing absolute directory (--dir or GSC_STUDY_DIR/GSC_EXPERIMENTS_DIR)")
    return folder


def _study_path(store_dir: Path, study_id: str) -> Path:
    if not isinstance(study_id, str) or not ID_RE.fullmatch(study_id):
        raise ValueError("study id must match [a-z0-9][a-z0-9_-]{0,63}")
    return store_dir / f"study-{study_id}.json"


def _eval_path(store_dir: Path, study_id: str, horizon_days: int) -> Path:
    if not isinstance(study_id, str) or not ID_RE.fullmatch(study_id):
        raise ValueError("study id must match [a-z0-9][a-z0-9_-]{0,63}")
    if not _is_int(horizon_days) or horizon_days not in HORIZONS:
        raise ValueError("horizon_days must be 7, 14, or 28")
    return store_dir / f"study-{study_id}.{horizon_days}.eval.json"


def _write_exclusive_private(path: Path, payload: dict) -> None:
    if path.is_symlink():
        raise ValueError(f"refusing symlink path: {path}")
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
    raw = json.dumps(payload, sort_keys=True, indent=2, allow_nan=False).encode("utf-8")
    max_bytes = STUDY_MAX_BYTES if path.name.endswith(".json") and not path.name.endswith(".eval.json") else EVAL_MAX_BYTES
    if len(raw) > max_bytes:
        raise ValueError("record exceeds maximum allowed size")
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)


def save_study(study: dict, store_dir: str | Path) -> Path:
    """Persist a frozen study exclusively with private permissions; refuse duplicates and bad rollbacks."""
    verified = verify_study(study)
    folder = resolve_store_dir(store_dir)
    target = _study_path(folder, verified["id"])

    existing = list_studies(folder)
    if "rollback_of" in verified:
        orig_matches = [s for s in existing if s["id"] == verified["rollback_of"]]
        if len(orig_matches) != 1:
            raise ValueError(f"rollback_of study not found: {verified['rollback_of']}")
        orig = orig_matches[0]
        for field in ("site_url", "locale", "device", "template", "search_type"):
            if verified[field] != orig[field]:
                raise ValueError(f"rollback {field} must match original study {orig['id']}")
        if _parse_iso_date(verified["deployed_on"], "deployed_on") < _parse_iso_date(orig["deployed_on"], "deployed_on"):
            raise ValueError("rollback deployed_on cannot precede original study deployed_on")

    for other in existing:
        if other["digest"] == verified["digest"]:
            raise ValueError(f"duplicate study digest already registered as {other['id']}")
        same_scope = all(
            other[k] == verified[k]
            for k in ("site_url", "locale", "device", "template", "search_type", "commit", "horizon_days")
        )
        if same_scope and other["pairs"] == verified["pairs"]:
            raise ValueError(f"duplicate study scope and pairs already registered as {other['id']}")

    _write_exclusive_private(target, verified)
    return target


def load_study(study_id: str, store_dir: str | Path) -> dict:
    """Load and digest-verify a registered study file."""
    folder = resolve_store_dir(store_dir)
    path = _study_path(folder, study_id)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > STUDY_MAX_BYTES:
        raise ValueError(f"study file missing, symlink, or oversized: {study_id}")
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    return verify_study(raw, expected_id=study_id)


def list_studies(store_dir: str | Path, site_url: str | None = None) -> list[dict]:
    """List all verified studies in the store directory (newest deployed_on first)."""
    folder = resolve_store_dir(store_dir)
    rows: list[dict] = []
    for path in sorted(folder.glob("study-*.json")):
        if path.name.endswith(".eval.json"):
            continue
        study_id = path.stem.removeprefix("study-")
        try:
            record = load_study(study_id, folder)
        except (OSError, ValueError, RecursionError):
            continue
        if site_url is not None and record["site_url"] != site_url:
            continue
        rows.append(record)
    return sorted(rows, key=lambda r: (r["deployed_on"], r["id"]), reverse=True)


def find_rollbacks(study_id: str, store_dir: str | Path) -> list[dict]:
    """Return verified studies registered as rollbacks of study_id."""
    return [s for s in list_studies(store_dir) if s.get("rollback_of") == study_id]


def save_evaluation(report: dict, store_dir: str | Path) -> Path:
    """Save an immutable evaluation snapshot exclusively without touching the frozen study."""
    if not isinstance(report, dict) or report.get("causal_claim") is not False:
        raise ValueError("invalid evaluation report")
    folder = resolve_store_dir(store_dir)
    path = _eval_path(folder, report["study_id"], report["horizon_days"])
    _write_exclusive_private(path, report)
    return path


def _load_json_file(path: Path) -> dict:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > STUDY_MAX_BYTES:
        raise ValueError(f"input file missing, symlink, or oversized: {path}")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("input file must contain a JSON object")
    return data


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gsc_study",
        description="Register frozen SEO URL-pair studies and evaluate aggregate outcomes.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_reg = sub.add_parser("register", help="Freeze a new study before deployment.")
    p_reg.add_argument("input", type=Path)
    p_reg.add_argument("--dir", dest="store_dir", default=None)
    p_reg.add_argument("--registered-on", default=None)

    p_rb = sub.add_parser("rollback", help="Register a rollback as a new immutable study.")
    p_rb.add_argument("original_id")
    p_rb.add_argument("input", type=Path)
    p_rb.add_argument("--dir", dest="store_dir", default=None)
    p_rb.add_argument("--registered-on", default=None)

    p_show = sub.add_parser("show", help="Load and digest-verify a registered study.")
    p_show.add_argument("study_id")
    p_show.add_argument("--dir", dest="store_dir", default=None)

    p_list = sub.add_parser("list", help="List verified registered studies.")
    p_list.add_argument("--dir", dest="store_dir", default=None)
    p_list.add_argument("--site", default=None)

    p_eval = sub.add_parser("evaluate", help="Evaluate later aggregate data against a frozen study.")
    p_eval.add_argument("study_id")
    p_eval.add_argument("input", type=Path)
    p_eval.add_argument("--dir", dest="store_dir", default=None)
    p_eval.add_argument("--save", action="store_true")

    p_pow = sub.add_parser("power", help="Compute sample size, MDE, or power guidance.")
    p_pow.add_argument("input", type=Path)

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for persistent SEO study registration and evaluation."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "register":
            raw = _load_json_file(args.input)
            study = build_study(raw, registered_on=args.registered_on)
            path = save_study(study, args.store_dir)
            output = {
                "id": study["id"],
                "digest": study["digest"],
                "path": str(path),
                "windows": window_dates(study["deployed_on"], study["horizon_days"]),
                "pairs": len(study["pairs"]),
                "primary_metric": study["primary_metric"],
            }
        elif args.command == "rollback":
            raw = _load_json_file(args.input)
            raw["rollback_of"] = args.original_id
            study = build_study(raw, registered_on=args.registered_on)
            path = save_study(study, args.store_dir)
            output = {
                "id": study["id"],
                "rollback_of": study["rollback_of"],
                "digest": study["digest"],
                "path": str(path),
                "windows": window_dates(study["deployed_on"], study["horizon_days"]),
            }
        elif args.command == "show":
            output = load_study(args.study_id, args.store_dir)
        elif args.command == "list":
            studies = list_studies(args.store_dir, site_url=args.site)
            output = {
                "count": len(studies),
                "studies": [
                    {
                        "id": s["id"],
                        "site_url": s["site_url"],
                        "locale": s["locale"],
                        "device": s["device"],
                        "template": s["template"],
                        "commit": s["commit"],
                        "horizon_days": s["horizon_days"],
                        "primary_metric": s["primary_metric"],
                        "deployed_on": s["deployed_on"],
                        "pairs": len(s["pairs"]),
                        "digest": s["digest"],
                        "rollback_of": s.get("rollback_of"),
                    }
                    for s in studies
                ],
            }
        elif args.command == "evaluate":
            study = load_study(args.study_id, args.store_dir)
            data = _load_json_file(args.input)
            rollbacks = find_rollbacks(study["id"], args.store_dir)
            output = evaluate_study(study, data, rollback_events=rollbacks)
            if args.save:
                saved = save_evaluation(output, args.store_dir)
                output["saved_to"] = str(saved)
        elif args.command == "power":
            raw = _load_json_file(args.input)
            allowed = {"pairs", "sd", "mde", "alpha", "power", "baseline_clicks", "metric"}
            extra = set(raw) - allowed
            if extra:
                raise ValueError(f"unexpected power input fields: {sorted(extra)}")
            output = power_guidance(**raw)
        else:
            raise ValueError(f"unknown command: {args.command}")
        print(json.dumps(output, allow_nan=False))
        return 0
    except (ValueError, TypeError, KeyError, FileExistsError, OSError, RecursionError) as exc:
        parser.error(str(exc))
        return 2  # pragma: no cover


if __name__ == "__main__":
    raise SystemExit(main())

def business_outcomes(data):
    """Secondary paired outcomes using the registered cohort and equal calendar windows."""
    study=verify_study(data["study"])
    windows=window_dates(study["deployed_on"],study["horizon_days"])
    if (data["study_digest"]!=study["digest"] or data["windows"]!=windows or
            any(data[k]!=study[k] for k in ("site_url","device","locale","commit"))
            or data["channel"]!="Organic Search" or not re.fullmatch("[A-Z]{3}",data["currency"])
            or data["complete"] is not True or data.get("overlap") is not False):
        raise ValueError("Incompatible outcome scope")
    pages=data["pages"]
    allowed={url for pair in study["pairs"] for url in pair}
    if not isinstance(pages,dict) or not set(pages)<=allowed:
        raise ValueError("Invalid outcome page")
    clusters=study.get("clusters")
    if "clusters" in data and data["clusters"] != clusters:
        raise ValueError("Register cluster assignments before deployment")
    sources = {"key_events":pages, "revenue_minor":pages}
    for key, field in (("crm","qualified_leads"), ("gsc","clicks")):
        if key not in data:
            continue
        source = data[key]
        if not isinstance(source, dict) or (key == "gsc" and (
                source.get("data_state") != "final" or source.get("overlap") is not False)):
            raise ValueError("Expected final non-overlapping series")
        if (source["authorized"] is not True or source["complete"] is not True
                or any(source[k]!=data[k] for k in ("site_url","windows","study_digest","commit","device","locale"))
                or not isinstance(source["pages"],dict) or not set(source["pages"]) <= allowed
                or (key=="crm" and source["channel"]!="Organic Search")
                or (key=="gsc" and source["search_type"]!=study["search_type"])):
            raise ValueError("Mismatched secondary series")
        sources[field] = source["pages"]
    metrics={}
    for metric, pages in sources.items():
        groups={}
        deltas,placebos=[],[]
        for left,right in study["pairs"]:
            differences=[]
            for period in ("pre1","pre2","post"):
                values=[pages.get(url,{}).get(period,{}).get(metric) for url in (left,right)]
                if any(x is not None and (type(x) is not int or abs(x)>10**15 or (metric!="revenue_minor" and x<0)) for x in values):
                    raise ValueError("Invalid outcome")
                if None in values:
                    break
                differences.append(values[0]-values[1])
            if len(differences)==3:
                unit = clusters[left] if clusters is not None else left
                groups.setdefault(unit,[]).append((differences[2]-differences[1],
                                                   differences[1]-differences[0]))
                deltas.append(differences[2]-differences[1])
                placebos.append(differences[1]-differences[0])
        n=len(deltas)
        if clusters is not None:
            deltas = [statistics.mean(x[0] for x in group) for group in groups.values()]
            placebos = [statistics.mean(x[1] for x in group) for group in groups.values()]
        enough=n==len(study["pairs"]) and len(deltas)>=5
        ci=list(_bootstrap_ci(deltas)) if enough else None
        pre=list(_bootstrap_ci(placebos)) if enough else None
        status=("insufficient_data" if not enough else "pretrend_warning" if _excludes_zero(*pre)
                else "uncertain" if not _excludes_zero(*ci) else "review_increase" if ci[0]>0 else "review_decrease")
        adjusted = list(_bootstrap_ci(deltas, family=len(sources))) if enough else None
        if enough and status != "pretrend_warning":
            if len(set(deltas)) == 1:
                status = "zero_variance_warning"
            elif not _excludes_zero(*adjusted):
                status = "uncertain"
        metrics[metric]=dict(status=status,pairs=n,units=len(deltas),family95=adjusted,
            unit="cluster" if clusters is not None else "pair",missing=len(study["pairs"])-n,
            mean_difference=statistics.mean(deltas) if n else None,bootstrap95=ci,placebo95=pre)
    return dict(study_id=study["id"],currency=data["currency"],metrics=metrics,causal=False,secondary=True)

def follow_up(data):
    """Track pre-registered windows without picking the most flattering horizon."""
    as_of = _parse_iso_date(data["as_of"], "as_of")
    observations = data["observations"]
    if not isinstance(observations,list) or not 1 <= len(observations) <= len(HORIZONS):
        raise ValueError("Supply one registered outcome per measured horizon")
    first = verify_study(observations[0]["study"])
    currency = observations[0].get("currency")
    if not isinstance(currency,str) or not re.fullmatch("[A-Z]{3}",currency):
        raise ValueError("Specify the three-letter study currency")
    cost = data.get("cost_minor")
    if cost is not None and (type(cost) is not int or not 1 <= cost <= 10**15
                             or data.get("currency") != currency):
        raise ValueError("Specify a positive cost in the study currency")
    reports = {}
    for item in observations:
        study = verify_study(item["study"])
        horizon = study["horizon_days"]
        if (horizon in reports or item.get("currency") != currency or any(study.get(k)!=first.get(k)
                for k in ("site_url","device","locale","commit","deployed_on","pairs","clusters",
                          "template","search_type","primary_metric"))):
            raise ValueError("Use unique windows with the same registered cohort")
        if study["registered_on"] > study["deployed_on"] or item["windows"]["post"][1] > as_of.isoformat():
            raise ValueError("Unregistered or immature observation")
        report = business_outcomes(item)
        revenue = report["metrics"]["revenue_minor"]
        scenario = None
        if cost and revenue["unit"]=="pair" and revenue["status"] in ("review_increase","review_decrease"):
            n = revenue["pairs"]
            scenario = dict(cost_minor=cost, net_revenue_range_minor=[
                round(v*n-cost) for v in revenue["family95"]], profit_estimate=False)
        benchmark = None
        clicks = report["metrics"].get("clicks")
        if clicks and clicks["pairs"] == len(study["pairs"]) and clicks["unit"] == "pair":
            pages = item["gsc"]["pages"]
            def totals(period, arm):
                return sum(pages[pair[arm]][period]["clicks"] for pair in study["pairs"])
            base = totals("pre2",0)
            control_change = totals("post",1)-totals("pre2",1)
            observed = totals("post",0)
            expected = base + control_change
            if expected >= 0:
                benchmark = dict(baseline=base,control_change=control_change,expected=expected,
                                 observed=observed,difference=observed-expected,
                                 status=clicks["status"],causal=False)
        reports[horizon] = dict(report, scenario=scenario, click_benchmark=benchmark)
    timeline = []
    for days in HORIZONS:
        due = window_dates(first["deployed_on"],days)["post"][1]
        status = "measured" if days in reports else "pending" if due>as_of.isoformat() else "missing"
        if days in reports and any(m["pairs"] != len(first["pairs"])
                                   for m in reports[days]["metrics"].values()):
            status = "insufficient"
        timeline.append(dict(days=days, due=due, status=status, outcome=reports.get(days)))
    return dict(commit=first["commit"], timeline=timeline, causal=False, exploratory=True,
                missing=sum(row["status"] in ("missing","insufficient") for row in timeline))
