"""Local deployment facts. Only the terminal can create records."""

import hashlib
import json
import os
import re
from datetime import date
from pathlib import Path
from gsc_page import inspect_markup, page_in_property


def _file(key):
    folder = Path(os.environ.get("GSC_EXPERIMENTS_DIR", ""))
    if (
        not folder.is_absolute()
        or not folder.is_dir()
        or not re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", key)
    ):
        raise ValueError
    return folder / ("seo-" + key + ".json")


def _validate(site_url, page_url, deployed_on):
    if not all(isinstance(v, str) for v in (site_url, page_url, deployed_on)):
        raise ValueError
    if not page_in_property(site_url, page_url) or "?" in page_url:
        raise ValueError
    published = date.fromisoformat(deployed_on)
    if published.isoformat() != deployed_on or published > date.today():
        raise ValueError


KINDS = (
    "title",
    "description",
    "content",
    "canonical",
    "indexing",
    "links",
    "schema",
    "template",
    "other",
)
ISSUES = ("ctr", "traffic", "coverage", "overlap", "technical", "other")


def markup_summary(page_url, html):
    """Persist only lengths and digests, never markup."""
    if len(html) > 500000:
        raise ValueError
    metadata = inspect_markup(page_url, html, True, full_metadata=True)[0]["metadata"]
    for field in ("headings", "resolved_canonical", "robots", "schema_types"):
        metadata[field] = [json.dumps(metadata[field], sort_keys=True, ensure_ascii=False)]
    return {
        key: {"length": len(values[0]), "sha256": hashlib.sha256(values[0].encode()).hexdigest()}
        for key in ("titles", "descriptions", "headings", "resolved_canonical", "robots", "schema_types")
        if len(values := metadata[key]) == 1
    }


def _revision(fields):
    for name, value in fields.items():
        if name == "summary":
            if not isinstance(value, dict) or set(value) - {"titles", "descriptions", "headings", "resolved_canonical", "robots", "schema_types"}:
                raise ValueError
            for entry in value.values():
                if (not isinstance(entry, dict) or set(entry) != {"length", "sha256"}
                        or type(entry["length"]) is not int or not 0 <= entry["length"] <= 500000
                        or not isinstance(entry["sha256"], str)
                        or not re.fullmatch("[0-9a-f]{64}", entry["sha256"])):
                    raise ValueError
        elif name in ("review_sha256", "rollback_of"):
            pattern = "[a-f0-9]{64}" if name == "review_sha256" else "[a-z0-9][a-z0-9_-]{0,63}"
            if not isinstance(value, str) or not re.fullmatch(pattern, value):
                raise ValueError
        elif name == "commit":
            if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{7,64}", value):
                raise ValueError
        elif name in ("actor", "note"):
            if (not isinstance(value, str) or not value.strip() or not value.isprintable()
                    or len(value) > (80 if name == "actor" else 500) or "<" in value or ">" in value):
                raise ValueError
        else:
            raise ValueError
    return fields


def save(key, site_url, page_url, deployed_on, kind="other", issue="other", *,
         actor=None, note=None, commit=None, summary=None, review_sha256=None, rollback_of=None):
    if kind not in KINDS or issue not in ISSUES:
        raise ValueError
    _validate(site_url, page_url, deployed_on)
    data = json.dumps(
        {
            **_revision({k: v for k, v in dict(actor=actor, note=note, commit=commit, summary=summary,
                                               review_sha256=review_sha256, rollback_of=rollback_of).items()
                         if v is not None}),
            "id": key,
            "kind": kind,
            "issue": issue,
            "site_url": site_url,
            "page_url": page_url,
            "deployed_on": deployed_on,
        }
    )
    if len(data) > 8192:
        raise ValueError
    fd = os.open(_file(key), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf8") as stream:
        stream.write(data)


def load(key, site_url):
    file = _file(key)
    if file.is_symlink() or not file.is_file() or file.stat().st_size > 8192:
        raise ValueError
    record = json.loads(file.read_text(encoding="utf8"))
    if not isinstance(record, dict):
        raise ValueError
    if (
        record.setdefault("kind", "other") not in KINDS
        or record.setdefault("issue", "other") not in ISSUES
    ):
        raise ValueError
    required = {
        "issue",
        "kind",
        "id",
        "site_url",
        "page_url",
        "deployed_on",
    }
    if not required <= set(record):
        raise ValueError
    _revision({k: record[k] for k in set(record) - required})
    if record["id"] != key or record["site_url"] != site_url:
        raise ValueError
    _validate(site_url, record["page_url"], record["deployed_on"])
    return record


def _snapshot_path(record, days):
    if days not in (7, 14, 28):
        raise ValueError
    return _file(record["id"]).with_suffix(f".{days}.result")


def snapshot(record, days, measurement):
    if measurement["status"] != "complete":
        raise ValueError
    change = measurement["after_minus_before"]["clicks"]
    noise = measurement.get("ctr_uncertainty")
    result = {
        "deployment": record,
        "click_delta": change,
        "ctr_pp": measurement["after_minus_before"].get("ctr_percentage_points"),
        "position_delta": measurement["after_minus_before"].get("position"),
        "impressions_delta": measurement["after_minus_before"].get("impressions"),
        "page_minus_rest_pp": measurement.get("page_minus_rest_pp"),
        "ctr_uncertain": not noise or noise["low_sample"] or noise["weak_signal"],
    }
    path = _snapshot_path(record, days)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf8") as stream:
        json.dump(result, stream, allow_nan=False)


def outcome(record, days):
    path = _snapshot_path(record, days)
    if not path.exists():
        return {"status": "unmeasured"}
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 16384:
        raise ValueError
    data = json.loads(path.read_text(encoding="utf8"))
    if not isinstance(data, dict) or data.get("deployment") != record:
        raise ValueError
    delta = data.get("click_delta")
    if (
        type(delta) not in (int, float)
        or not abs(delta) < 1e16
        or type(data.get("ctr_uncertain")) is not bool
    ):
        raise ValueError
    metrics = {
        k: data.get(k) for k in ("ctr_pp", "position_delta", "impressions_delta", "page_minus_rest_pp")
    }
    if any(
        x is not None and (type(x) not in (float, int) or not abs(x) < 1e16)
        for x in metrics.values()
    ):
        raise ValueError
    return {
        **metrics,
        "status": "up" if delta > 0 else "down" if delta < 0 else "flat",
        "click_delta": delta,
        "ctr_uncertain": data["ctr_uncertain"],
    }


def _records(site):
    rows = []
    for path in _file("probe").parent.glob("seo-*.json"):
        try:
            record = load(path.stem[4:], site)
        except (OSError, ValueError, RecursionError):
            continue
        rows.append(record)
    return sorted(rows, key=lambda r: (r["deployed_on"], r["id"]), reverse=True)


def lessons(site, page, kind, days=28, records=None, results=None):
    """Summarize nearby pages, keeping ambiguous measurements separate."""
    from statistics import median
    from urllib.parse import urlsplit
    def section(url):
        parsed = urlsplit(url)
        return parsed.netloc, parsed.path.strip("/").partition("/")[0]

    if not page_in_property(site,page) or kind not in KINDS or days not in (7,14,28):
        raise ValueError("Invalid study scope")
    rows = _records(site) if records is None else records
    if any(r["site_url"] != site for r in rows):
        raise ValueError("Mixed study scope")
    related = [r for r in rows if r["kind"]==kind and section(r["page_url"])==section(page)]
    rolled = {r.get("rollback_of") for r in rows if r.get("rollback_of")}
    excluded = {"rollback":0,"overlap":0,"unmeasured":0,"invalid":0}
    deltas=[]
    declines=[]
    relative=[]
    uncertain=0
    cache={} if results is None else results
    for row in related[:50]:
        key=row["id"]
        if row.get("rollback_of") or key in rolled:
            excluded["rollback"]+=1
            continue
        day=date.fromisoformat(row["deployed_on"])
        if any(other["id"]!=key and (other["page_url"]==row["page_url"] or "template" in (kind,other["kind"]))
               and abs((date.fromisoformat(other["deployed_on"])-day).days)<=days for other in rows):
            excluded["overlap"]+=1
            continue
        try:
            if key not in cache:
                cache[key]=outcome(row,days)
            obs=cache[key]
        except (ValueError,OSError,RecursionError):
            excluded["invalid"]+=1
            continue
        if obs["status"] in ("invalid","unmeasured"):
            excluded[obs["status"]]+=1
            continue
        deltas.append(obs["click_delta"])
        uncertain+=int(obs["ctr_uncertain"])
        if obs.get("page_minus_rest_pp") is not None:
            relative.append(obs["page_minus_rest_pp"])
        if obs["click_delta"]<0:
            declines.append(key)
    return dict(days=days, matched=len(related), truncated=len(related)>50, measured=len(deltas),
                excluded=excluded, prior_declines=declines[:10], uncertain_ctr=uncertain,
                median_click_delta=median(deltas) if deltas else None,
                relative_count=len(relative), median_page_minus_rest_pp=median(relative) if relative else None,
                advice="review_declines" if declines else "insufficient_history" if len(deltas)<3 else "inspect_comparables",
                causal=False)


def preview_history(site, page, kind, days):
    records = _records(site)
    results = {}
    recent = history(site, None, kind, days, 10, records, results)
    exact = history(site, page, None, days, 50, records, results)
    recent["lessons"] = lessons(site,page,kind,days,records,results)
    return recent, exact


def history(site, page, kind, days, limit, records=None, results=None):
    if (
        days not in (7, 14, 28)
        or not 1 <= limit <= 50
        or (kind and kind not in KINDS)
        or (page and not page_in_property(site, page))
    ):
        raise ValueError
    if results is None:
        results = {}
    rows = [r.copy() for r in (_records(site) if records is None else records)
            if (not page or r["page_url"] == page) and (not kind or r["kind"] == kind)]
    selected = rows[:limit]
    for r in selected:
        try:
            if r["id"] not in results:
                results[r["id"]] = outcome(r, days)
            result = results[r["id"]]
        except (OSError, ValueError, RecursionError):
            result = {"status": "invalid"}
        r["outcome"] = result
    return {
        "days": days,
        "matched": len(rows),
        "records": selected,
        "review_before_repeating": [
            r["id"] for r in selected if r["outcome"]["status"] == "down"
            and (r["outcome"]["click_delta"] < -1 or not r["outcome"]["ctr_uncertain"])
        ],
        "note": "Observed click direction only. Check overlapping releases and seasonality before repeating changes.",
    }


def overlaps(record, days):
    """Identify other deployments within either measurement window."""
    events = []
    for path in _file("probe").parent.glob("seo-*.json"):
        try:
            other = load(path.stem[4:], record["site_url"])
        except (OSError, ValueError, RecursionError):
            continue
        if other["id"] == record["id"]:
            continue
        if other["page_url"] != record["page_url"] and "template" not in (
            other["kind"],
            record["kind"],
        ):
            continue
        if (
            abs(
                (
                    date.fromisoformat(other["deployed_on"])
                    - date.fromisoformat(record["deployed_on"])
                ).days
            )
            <= days
        ):
            events.append(other["id"])
    return sorted(events)
