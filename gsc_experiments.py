"""Local deployment facts. Only the terminal can create records."""

import json
import os
import re
from datetime import date
from pathlib import Path
from gsc_page import page_in_property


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


def save(key, site_url, page_url, deployed_on, kind="other", issue="other"):
    if kind not in KINDS or issue not in ISSUES:
        raise ValueError
    _validate(site_url, page_url, deployed_on)
    data = json.dumps(
        {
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
    if set(record) != {
        "issue",
        "kind",
        "id",
        "site_url",
        "page_url",
        "deployed_on",
    }:
        raise ValueError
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
        k: data.get(k) for k in ("ctr_pp", "impressions_delta", "page_minus_rest_pp")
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


def history(site, page, kind, days, limit):
    if (
        days not in (7, 14, 28)
        or not 1 <= limit <= 50
        or (kind and kind not in KINDS)
        or (page and not page_in_property(site, page))
    ):
        raise ValueError
    rows = []
    for path in _file("probe").parent.glob("seo-*.json"):
        try:
            record = load(path.stem[4:], site)
        except (OSError, ValueError, RecursionError):
            continue
        if (page and record["page_url"] != page) or (kind and record["kind"] != kind):
            continue
        rows.append(record)
    rows.sort(key=lambda r: (r["deployed_on"], r["id"]), reverse=True)
    selected = rows[:limit]
    for r in selected:
        try:
            result = outcome(r, days)
        except (OSError, ValueError, RecursionError):
            result = {"status": "invalid"}
        r["outcome"] = result
    return {
        "days": days,
        "matched": len(rows),
        "records": selected,
        "review_before_repeating": [
            r["id"] for r in selected if r["outcome"]["status"] == "down"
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
