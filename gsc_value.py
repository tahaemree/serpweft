"""Pure page-level value reporting over GSC aggregate rows and GA4 landing page exports."""

import copy
import math
import re
from datetime import date
from urllib.parse import quote, urlsplit

_ISO_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_CURRENCY_RE = re.compile(r"[A-Z]{3}")
_HOST_RE = re.compile(r"[A-Za-z0-9.-]+")
_PERIOD_KEYS = ("previous", "current")
_ORDER_MODES = ("default", "business_context")
_EXPECTED_CHANNEL = "Organic Search"
_DEFAULT_VERIFY = (
    "Map the exact route to source",
    "Check intent, render and compare sibling routes",
    "Record actual deployment date",
)
_GSC_COVERAGE_FLAGS = (
    ("capped", "capped"),
    ("sampled", "sampled"),
)
_GA4_COVERAGE_FLAGS = (
    ("capped", "capped"),
    ("thresholded", "thresholded"),
    ("other", "other_row_loss"),
)
_ALIGNMENT_MISMATCH_CODES = frozenset(
    {
        "period_dates_mismatch",
        "period_length_mismatch",
        "period_overlap_or_order",
        "timezone_mismatch",
        "hostname_mismatch",
        "channel_mismatch",
    }
)


def _reject_query_keys(obj, field):
    if "query" in obj or "queries" in obj:
        raise ValueError(f"{field}: query attribution is not supported")


def _req_non_neg_int(value, field):
    if type(value) is not int or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")
    return value


def _non_neg_int(value, field):
    if value is None:
        return None
    return _req_non_neg_int(value, field)


def _non_neg_num(value, field):
    if value is None:
        return None
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError(f"{field} must be a non-negative finite number or null")
    return value


def _parse_date(value, field):
    if type(value) is not str or not _ISO_DATE_RE.fullmatch(value):
        raise ValueError(f"{field} must be an ISO YYYY-MM-DD date string")
    return date.fromisoformat(value)


def _parse_period_dates(obj, field):
    start = _parse_date(obj["start"], f"{field}.start")
    end = _parse_date(obj["end"], f"{field}.end")
    if start > end:
        raise ValueError(f"{field}.start must not be after {field}.end")
    return start, end, (end - start).days + 1


def _parse_currency(value, field):
    if value is None:
        return None
    if type(value) is not str or not _CURRENCY_RE.fullmatch(value):
        raise ValueError(f"{field} must be a 3-letter uppercase ISO currency code or null")
    return value


def _parse_text(value, field):
    if value is None:
        return None
    if type(value) is not str or not value.strip() or not value.isprintable():
        raise ValueError(f"{field} must be a non-empty printable string or null")
    return value.strip()


def _normalize_url(url, field):
    if type(url) is not str or not url or not url.isprintable() or any(c.isspace() for c in url):
        raise ValueError(f"{field} must be a valid printable URL string")
    parts = urlsplit(url)
    host = parts.hostname
    if (
        parts.scheme not in ("https", "http")
        or not host
        or parts.username is not None
        or parts.password is not None
        or parts.fragment
    ):
        raise ValueError(f"{field} must be an http(s) URL without credentials or fragment")
    port = parts.port
    netloc = f"[{host}]" if ":" in host else host
    if port is not None:
        netloc = f"{netloc}:{port}"
    path = quote(parts.path, safe="/%:@!$&'()*+,;=-._~")

    def escape(match):
        char = chr(int(match[1], 16))
        return char if re.fullmatch(r"[A-Za-z0-9._~-]", char) else "%" + match[1].upper()

    path = re.sub(r"%([a-fA-F0-9]{2})", escape, path)
    normalized = parts._replace(scheme=parts.scheme.lower(), netloc=netloc, path=path).geturl()
    return normalized, host


def _parse_declared_hosts(obj, field):
    hosts = set()
    origin = obj.get("origin")
    if origin is not None:
        if type(origin) is not str:
            raise ValueError(f"{field}.origin must be a string or null")
        parts = urlsplit(origin)
        if parts.scheme not in ("https", "http") or not parts.hostname or origin != f"{parts.scheme}://{parts.hostname}":
            raise ValueError(f"{field}.origin must be a bare http(s) origin")
        hosts.add(parts.hostname)
    hostname = obj.get("hostname")
    if hostname is not None:
        if type(hostname) is not str or not _HOST_RE.fullmatch(hostname) or hostname.startswith(".") or hostname.endswith(".") or ".." in hostname:
            raise ValueError(f"{field}.hostname must be a bare hostname")
        hosts.add(hostname.lower())
    return hosts


def _parse_coverage(raw, flags, required_complete, field):
    if raw is None or raw == "unknown":
        return "unknown", None, [], None
    if type(raw) is not dict:
        raise ValueError(f"{field} must be 'unknown', null, or a coverage dict")
    tz = _parse_text(raw.get("timezone"), f"{field}.timezone")
    issues = []
    has_unknown = False
    for key, code in flags:
        if key in raw:
            val = raw[key]
            if val is not None and type(val) is not bool:
                raise ValueError(f"{field}.{key} must be a boolean or null")
            if val is True:
                issues.append(code)
            elif val is None:
                has_unknown = True
    if issues:
        complete = False
    elif not has_unknown and all(raw.get(key) is False for key in required_complete):
        complete = True
    else:
        complete = None
    return copy.deepcopy(raw), tz, issues, complete


def _parse_gsc_period(obj, name, parent_tzs, parent_hosts, parent_coverage):
    field = f"gsc.{name}"
    if type(obj) is not dict:
        raise ValueError(f"{field} must be a dict")
    _reject_query_keys(obj, field)
    start, end, days = _parse_period_dates(obj, field)
    raw_rows = obj["rows"]
    if type(raw_rows) is not list:
        raise ValueError(f"{field}.rows must be a list")
    tzs = set(parent_tzs)
    own_tz = _parse_text(obj.get("timezone"), f"{field}.timezone")
    if own_tz is not None:
        tzs.add(own_tz)
    hosts = set(parent_hosts) | _parse_declared_hosts(obj, field)
    raw_cov = obj["coverage"] if "coverage" in obj else parent_coverage
    coverage, cov_tz, issues, complete = _parse_coverage(
        raw_cov, _GSC_COVERAGE_FLAGS, ("capped",), f"{field}.coverage"
    )
    if cov_tz is not None:
        tzs.add(cov_tz)
    pages = {}
    for index, row in enumerate(raw_rows):
        row_field = f"{field}.rows[{index}]"
        if type(row) is not dict:
            raise ValueError(f"{row_field} must be a dict")
        _reject_query_keys(row, row_field)
        keys = row["keys"]
        if type(keys) not in (list, tuple) or len(keys) != 1:
            raise ValueError(f"{row_field}.keys must contain exactly one page URL; query attribution is not supported")
        url, host = _normalize_url(keys[0], f"{row_field}.keys[0]")
        if url in pages:
            raise ValueError(f"{row_field} duplicates page {url}")
        clicks = _req_non_neg_int(row["clicks"], f"{row_field}.clicks")
        impressions = _non_neg_int(row.get("impressions"), f"{row_field}.impressions")
        position = _non_neg_num(row.get("position"), f"{row_field}.position")
        ctr = clicks / impressions if impressions else None
        pages[url] = {
            "clicks": clicks,
            "impressions": impressions,
            "position": position,
            "ctr": ctr,
        }
        hosts.add(host)
    return {
        "start": start,
        "end": end,
        "days": days,
        "pages": pages,
        "timezones": tzs,
        "hosts": hosts,
        "coverage": coverage,
        "coverage_issues": issues,
        "coverage_complete": complete,
    }


def _parse_ga4_period(obj, name):
    field = f"ga4.{name}"
    if type(obj) is not dict:
        raise ValueError(f"{field} must be a dict")
    _reject_query_keys(obj, field)
    dims = obj.get("dimensions")
    if dims is not None:
        if type(dims) not in (list, tuple):
            raise ValueError(f"{field}.dimensions must be a list")
        if any(type(d) is str and "query" in d.lower() for d in dims):
            raise ValueError(f"{field}.dimensions: query attribution is not supported")
    start, end, days = _parse_period_dates(obj, field)
    skipped = _non_neg_int(obj.get("skipped"), f"{field}.skipped")
    channel = _parse_text(obj.get("channel"), f"{field}.channel")
    currency = _parse_currency(obj.get("currency"), f"{field}.currency")
    coverage, cov_tz, issues, complete = _parse_coverage(
        obj.get("coverage", "unknown"),
        _GA4_COVERAGE_FLAGS,
        ("capped", "thresholded", "other"),
        f"{field}.coverage",
    )
    if skipped is not None and skipped > 0:
        issues.append("skipped_paths")
        complete = False
    tzs = set()
    top_tz = _parse_text(obj.get("timezone"), f"{field}.timezone")
    if top_tz is not None:
        tzs.add(top_tz)
    if cov_tz is not None:
        tzs.add(cov_tz)
    hosts = _parse_declared_hosts(obj, field)
    raw_pages = obj["pages"]
    if type(raw_pages) is not dict:
        raise ValueError(f"{field}.pages must be a dict")
    pages = {}
    row_currencies = set()
    has_revenue = False
    for raw_url, metrics in raw_pages.items():
        url, host = _normalize_url(raw_url, f"{field}.pages key")
        if url in pages:
            raise ValueError(f"{field}.pages duplicates page {url}")
        if type(metrics) is not dict:
            raise ValueError(f"{field}.pages[{raw_url!r}] must be a dict")
        _reject_query_keys(metrics, f"{field}.pages[{raw_url!r}]")
        sessions = _non_neg_int(metrics.get("sessions"), f"{field}.pages[{raw_url!r}].sessions")
        key_events = _non_neg_num(metrics.get("key_events"), f"{field}.pages[{raw_url!r}].key_events")
        revenue = _non_neg_num(metrics.get("revenue"), f"{field}.pages[{raw_url!r}].revenue")
        row_currency = _parse_currency(metrics.get("currency"), f"{field}.pages[{raw_url!r}].currency")
        if row_currency is not None:
            row_currencies.add(row_currency)
        if revenue is not None:
            has_revenue = True
        pages[url] = {
            "sessions": sessions,
            "key_events": key_events,
            "events_per_session": (key_events / sessions) if (key_events is not None and sessions) else None,
            "revenue": revenue,
            "revenue_per_session": (revenue / sessions) if (revenue is not None and sessions) else None,
            "currency": row_currency if row_currency is not None else currency,
        }
        hosts.add(host)
    all_currencies = ({currency} if currency is not None else set()) | row_currencies
    return {
        "start": start,
        "end": end,
        "days": days,
        "skipped": skipped,
        "channel": channel,
        "currency": currency,
        "currencies": all_currencies,
        "has_revenue": has_revenue,
        "pages": pages,
        "timezones": tzs,
        "hosts": hosts,
        "coverage": coverage,
        "coverage_issues": issues,
        "coverage_complete": complete,
    }


def _parse_backlog(raw_backlog):
    if raw_backlog is None:
        return None
    if type(raw_backlog) is not list:
        raise ValueError("backlog must be a list of task dicts")
    tasks = []
    seen = set()
    hosts = set()
    for index, item in enumerate(raw_backlog):
        field = f"backlog[{index}]"
        if type(item) is not dict:
            raise ValueError(f"{field} must be a dict")
        url, host = _normalize_url(item["page"], f"{field}.page")
        if url in seen:
            raise ValueError(f"{field} duplicates page {url}")
        seen.add(url)
        hosts.add(host)
        priority = item.get("priority")
        if priority is not None and (type(priority) is not int or priority < 0):
            raise ValueError(f"{field}.priority must be a non-negative integer or null")
        signals = item.get("signals", [])
        if type(signals) is not list or any(type(s) is not dict for s in signals):
            raise ValueError(f"{field}.signals must be a list of dicts")
        verify = item.get("verify", list(_DEFAULT_VERIFY))
        if type(verify) is not list or any(type(v) is not str for v in verify):
            raise ValueError(f"{field}.verify must be a list of strings")
        action = item.get("action")
        if action is not None and type(action) is not str:
            raise ValueError(f"{field}.action must be a string or null")
        tasks.append(
            {
                "page": url,
                "priority": priority,
                "signals": copy.deepcopy(signals),
                "verify": list(verify),
                "action": action if action is not None else "verify_source",
            }
        )
    return tasks, hosts


def _single_or_none(values):
    return next(iter(values)) if len(values) == 1 else None


def _pct_change(previous, current):
    if previous is None or current is None or previous <= 0:
        return None
    return round(100 * (current - previous) / previous, 2)


def _round_opt(value, digits):
    if value is None:
        return None
    return round(value, digits)


def _build_default_tasks(gsc_prev, gsc_curr):
    prev_pages = gsc_prev["pages"]
    curr_pages = gsc_curr["pages"]
    capped = gsc_curr["coverage_complete"] is False and "capped" in gsc_curr["coverage_issues"]
    all_urls = sorted(prev_pages.keys() | curr_pages.keys())
    tasks = []
    for url in all_urls:
        a = prev_pages.get(url)
        b = curr_pages.get(url)
        priority = None
        signals = []
        action = "review"
        if a is not None and b is not None:
            lost = a["clicks"] - b["clicks"]
            if lost > 0:
                priority = 1
                action = "verify_source"
                signals.append(
                    {
                        "kind": "click_loss",
                        "check": "Run plan_page_fix and verify query intent.",
                        "evidence": {"lost_clicks": lost},
                    }
                )
        elif a is not None and b is None and not capped and a["clicks"] > 0:
            priority = 2
            action = "investigate"
            signals.append(
                {
                    "kind": "missing",
                    "check": "Confirm by exact filter and inspect redirects and indexing.",
                    "evidence": {"previous_clicks": a["clicks"], "current_clicks": None},
                }
            )
        tasks.append(
            {
                "page": url,
                "priority": priority,
                "signals": signals,
                "verify": list(_DEFAULT_VERIFY),
                "action": action,
            }
        )
    return tasks


def value_report(data):
    """Build a pure, page-level GSC + GA4 value report without reading files or attributing queries."""
    if type(data) is not dict:
        raise ValueError("input must be a JSON object")
    _reject_query_keys(data, "input")
    order = data.get("order", "default")
    if order not in _ORDER_MODES:
        raise ValueError(f"order must be one of {_ORDER_MODES}")
    limit = data.get("limit")
    if limit is not None and (type(limit) is not int or limit < 1):
        raise ValueError("limit must be a positive integer or null")

    raw_gsc = data["gsc"]
    raw_ga4 = data["ga4"]
    if type(raw_gsc) is not dict or type(raw_ga4) is not dict:
        raise ValueError("gsc and ga4 must be dicts")
    _reject_query_keys(raw_gsc, "gsc")
    _reject_query_keys(raw_ga4, "ga4")

    gsc_parent_tz = _parse_text(raw_gsc.get("timezone"), "gsc.timezone")
    gsc_parent_tzs = {gsc_parent_tz} if gsc_parent_tz is not None else set()
    gsc_parent_hosts = _parse_declared_hosts(raw_gsc, "gsc")
    gsc_parent_cov = raw_gsc.get("coverage", "unknown")

    gsc = {
        name: _parse_gsc_period(raw_gsc[name], name, gsc_parent_tzs, gsc_parent_hosts, gsc_parent_cov)
        for name in _PERIOD_KEYS
    }
    ga4 = {name: _parse_ga4_period(raw_ga4[name], name) for name in _PERIOD_KEYS}

    parsed_backlog = _parse_backlog(data.get("backlog"))
    backlog_supplied = parsed_backlog is not None
    if backlog_supplied:
        base_tasks, backlog_hosts = parsed_backlog
    else:
        base_tasks = _build_default_tasks(gsc["previous"], gsc["current"])
        backlog_hosts = set()

    mismatches = []
    warnings = []

    def add_mismatch(code, scope, message):
        mismatches.append({"code": code, "scope": scope, "message": message})

    def add_warning(code, scope, message):
        warnings.append({"code": code, "scope": scope, "message": message})

    # Period date checks.
    date_details = []
    period_aligned = {}
    for name in _PERIOD_KEYS:
        gp, ap = gsc[name], ga4[name]
        same = (gp["start"], gp["end"]) == (ap["start"], ap["end"])
        period_aligned[name] = same
        if not same:
            msg = (
                f"{name} dates differ: GSC {gp['start'].isoformat()}..{gp['end'].isoformat()} "
                f"vs GA4 {ap['start'].isoformat()}..{ap['end'].isoformat()}"
            )
            date_details.append(msg)
            add_mismatch("period_dates_mismatch", name, msg)

    ga4_order_ok = ga4["previous"]["end"] < ga4["current"]["start"]
    gsc_order_ok = gsc["previous"]["end"] < gsc["current"]["start"]
    ga4_length_ok = ga4["previous"]["days"] == ga4["current"]["days"]
    gsc_length_ok = gsc["previous"]["days"] == gsc["current"]["days"]
    if not gsc_length_ok:
        msg = f"GSC period lengths differ: {gsc['previous']['days']} vs {gsc['current']['days']} days"
        date_details.append(msg)
        add_mismatch("period_length_mismatch", "gsc", msg)
    if not ga4_length_ok:
        msg = f"GA4 period lengths differ: {ga4['previous']['days']} vs {ga4['current']['days']} days"
        date_details.append(msg)
        add_mismatch("period_length_mismatch", "ga4", msg)
    if not gsc_order_ok:
        msg = "GSC previous and current periods overlap or are reversed"
        date_details.append(msg)
        add_mismatch("period_overlap_or_order", "gsc", msg)
    if not ga4_order_ok:
        msg = "GA4 previous and current periods overlap or are reversed"
        date_details.append(msg)
        add_mismatch("period_overlap_or_order", "ga4", msg)

    gap_days = None
    contiguous = None
    if gsc_order_ok and ga4_order_ok and all(period_aligned.values()):
        gap_days = (gsc["current"]["start"] - gsc["previous"]["end"]).days - 1
        contiguous = gap_days == 0
        if gap_days > 0:
            add_warning("period_gap", "periods", f"There is a {gap_days}-day gap between previous and current periods")

    date_status = "aligned" if all(period_aligned.values()) and gsc_length_ok and ga4_length_ok and gsc_order_ok and ga4_order_ok else "mismatch"

    # Timezone checks.
    gsc_tzs = gsc["previous"]["timezones"] | gsc["current"]["timezones"]
    ga4_tzs = ga4["previous"]["timezones"] | ga4["current"]["timezones"]
    all_tzs = gsc_tzs | ga4_tzs
    tz_details = []
    ga4_tz_ok = len(ga4_tzs) <= 1
    if len(gsc_tzs) > 1:
        msg = f"GSC has multiple timezones: {sorted(gsc_tzs)}"
        tz_details.append(msg)
        add_mismatch("timezone_mismatch", "gsc", msg)
    if len(ga4_tzs) > 1:
        msg = f"GA4 has multiple timezones: {sorted(ga4_tzs)}"
        tz_details.append(msg)
        add_mismatch("timezone_mismatch", "ga4", msg)
    if len(gsc_tzs) == 1 and len(ga4_tzs) == 1 and gsc_tzs != ga4_tzs:
        msg = f"Timezone differs: GSC {sorted(gsc_tzs)[0]} vs GA4 {sorted(ga4_tzs)[0]}"
        tz_details.append(msg)
        add_mismatch("timezone_mismatch", "alignment", msg)
    if len(all_tzs) > 1:
        tz_status = "mismatch"
    elif not gsc_tzs or not ga4_tzs:
        tz_status = "unknown"
        missing = [label for label, s in (("GSC", gsc_tzs), ("GA4", ga4_tzs)) if not s]
        msg = f"Timezone unknown for {', '.join(missing)}"
        tz_details.append(msg)
        add_warning("timezone_unknown", "timezone", msg)
    else:
        tz_status = "aligned"

    # Hostname checks.
    gsc_hosts = gsc["previous"]["hosts"] | gsc["current"]["hosts"] | backlog_hosts
    ga4_hosts = ga4["previous"]["hosts"] | ga4["current"]["hosts"]
    host_details = []
    ga4_host_ok = len(ga4_hosts) <= 1
    if len(gsc_hosts) > 1:
        msg = f"GSC/backlog has multiple hostnames: {sorted(gsc_hosts)}"
        host_details.append(msg)
        add_mismatch("hostname_mismatch", "gsc", msg)
    if len(ga4_hosts) > 1:
        msg = f"GA4 has multiple hostnames: {sorted(ga4_hosts)}"
        host_details.append(msg)
        add_mismatch("hostname_mismatch", "ga4", msg)
    if len(gsc_hosts) == 1 and len(ga4_hosts) == 1 and gsc_hosts != ga4_hosts:
        msg = f"Hostname differs: GSC {sorted(gsc_hosts)[0]} vs GA4 {sorted(ga4_hosts)[0]}"
        host_details.append(msg)
        add_mismatch("hostname_mismatch", "alignment", msg)
    if len(gsc_hosts) > 1 or len(ga4_hosts) > 1 or (gsc_hosts and ga4_hosts and gsc_hosts != ga4_hosts):
        host_status = "mismatch"
    elif not gsc_hosts or not ga4_hosts:
        host_status = "unknown"
        missing = [label for label, s in (("GSC", gsc_hosts), ("GA4", ga4_hosts)) if not s]
        msg = f"Hostname unknown for {', '.join(missing)}"
        host_details.append(msg)
        add_warning("hostname_unknown", "hostname", msg)
    else:
        host_status = "aligned"

    # Channel checks.
    channels = {name: ga4[name]["channel"] for name in _PERIOD_KEYS}
    channel_details = []
    ga4_channel_ok = True
    channel_mismatch = False
    for name in _PERIOD_KEYS:
        ch = channels[name]
        if ch is not None and ch != _EXPECTED_CHANNEL:
            msg = f"GA4 {name} channel is {ch!r}, expected {_EXPECTED_CHANNEL!r}"
            channel_details.append(msg)
            add_mismatch("channel_mismatch", name, msg)
            ga4_channel_ok = False
            channel_mismatch = True
    if channel_mismatch:
        channel_status = "mismatch"
    elif any(ch is None for ch in channels.values()):
        channel_status = "unknown"
        missing = [name for name in _PERIOD_KEYS if channels[name] is None]
        msg = f"GA4 channel unknown for {', '.join(missing)}"
        channel_details.append(msg)
        add_warning("channel_unknown", "channel", msg)
    else:
        channel_status = "aligned"

    # Currency & revenue alignment checks.
    prev_currencies = ga4["previous"]["currencies"]
    curr_currencies = ga4["current"]["currencies"]
    all_currencies = prev_currencies | curr_currencies
    any_revenue = ga4["previous"]["has_revenue"] or ga4["current"]["has_revenue"]
    currency_details = []
    revenue_comparable = False
    uniform_currency = None
    if len(all_currencies) > 1:
        currency_status = "mismatch"
        msg = f"GA4 revenue currencies differ: {sorted(all_currencies)}"
        currency_details.append(msg)
        add_mismatch("currency_mismatch", "ga4", msg)
    elif any_revenue and (not prev_currencies or not curr_currencies):
        # Allow revenue display where present, but suppress cross-period delta unless both sides share a known currency.
        currency_status = "unknown"
        msg = "Revenue supplied without a known currency for both periods"
        currency_details.append(msg)
        add_warning("currency_unknown", "ga4", msg)
    elif len(all_currencies) == 1:
        uniform_currency = next(iter(all_currencies))
        currency_status = "aligned"
        revenue_comparable = True
    else:
        currency_status = "not_provided"

    # Coverage checks.
    def summarize_coverage(source_name, periods):
        issues = sorted(
            {f"{name}:{code}" for name in _PERIOD_KEYS for code in periods[name]["coverage_issues"]}
        )
        states = [periods[name]["coverage_complete"] for name in _PERIOD_KEYS]
        if False in states:
            complete = False
            add_warning("coverage_incomplete", source_name, f"{source_name.upper()} coverage incomplete: {', '.join(issues)}")
        elif None in states:
            complete = None
            add_warning("coverage_unknown", source_name, f"{source_name.upper()} coverage completeness is unknown")
        else:
            complete = True
        return {
            "previous": periods["previous"]["coverage"],
            "current": periods["current"]["coverage"],
            "complete": complete,
            "issues": issues,
        }

    gsc_cov_summary = summarize_coverage("gsc", gsc)
    ga4_cov_summary = summarize_coverage("ga4", ga4)

    ga4_self_aligned = ga4_length_ok and ga4_order_ok and ga4_tz_ok and ga4_host_ok and ga4_channel_ok
    aligned = not any(m["code"] in _ALIGNMENT_MISMATCH_CODES for m in mismatches)

    # Build enriched task list in backlog shape.
    tasks = []
    sort_keys = {}
    matched_ga4_pages = 0
    unmatched_gsc_pages = 0
    traffic_up_events_down_count = 0

    for task in base_tasks:
        url = task["page"]
        g_prev = gsc["previous"]["pages"].get(url)
        g_curr = gsc["current"]["pages"].get(url)
        a_prev = ga4["previous"]["pages"].get(url)
        a_curr = ga4["current"]["pages"].get(url)

        prev_clicks = g_prev["clicks"] if g_prev is not None else None
        curr_clicks = g_curr["clicks"] if g_curr is not None else None
        clicks_change = (curr_clicks - prev_clicks) if (prev_clicks is not None and curr_clicks is not None) else None
        lost_clicks_raw = (prev_clicks - curr_clicks if prev_clicks > curr_clicks else 0) if (prev_clicks is not None and curr_clicks is not None) else None

        ga4_matched = a_prev is not None or a_curr is not None
        if ga4_matched:
            matched_ga4_pages += 1
        else:
            unmatched_gsc_pages += 1

        prev_sessions = a_prev["sessions"] if a_prev is not None else None
        curr_sessions = a_curr["sessions"] if a_curr is not None else None
        sessions_change = (curr_sessions - prev_sessions) if (prev_sessions is not None and curr_sessions is not None) else None

        prev_events = a_prev["key_events"] if a_prev is not None else None
        curr_events = a_curr["key_events"] if a_curr is not None else None
        events_change = (curr_events - prev_events) if (prev_events is not None and curr_events is not None) else None

        prev_eps = a_prev["events_per_session"] if a_prev is not None else None
        curr_eps = a_curr["events_per_session"] if a_curr is not None else None
        eps_change = (curr_eps - prev_eps) if (prev_eps is not None and curr_eps is not None) else None

        prev_rev = a_prev["revenue"] if a_prev is not None else None
        curr_rev = a_curr["revenue"] if a_curr is not None else None
        prev_rps = a_prev["revenue_per_session"] if a_prev is not None else None
        curr_rps = a_curr["revenue_per_session"] if a_curr is not None else None
        rev_change = (curr_rev - prev_rev) if (revenue_comparable and prev_rev is not None and curr_rev is not None) else None
        rev_change_pct = _pct_change(prev_rev, curr_rev) if revenue_comparable else None

        # Compute traffic_up_events_down strictly from aligned periods and known changes.
        sources = []
        if not ga4_self_aligned:
            flag = None
        else:
            events_down = (events_change < 0) if events_change is not None else None
            sessions_up = (sessions_change > 0) if sessions_change is not None else None
            clicks_up = (clicks_change > 0) if (aligned and clicks_change is not None) else None
            if events_down is None or (sessions_up is None and clicks_up is None):
                flag = None
            else:
                if events_down:
                    if clicks_up is True:
                        sources.append("gsc_clicks")
                    if sessions_up is True:
                        sources.append("ga4_sessions")
                flag = bool(sources)

        signals = task["signals"]
        action = task["action"]
        if flag is True:
            traffic_up_events_down_count += 1
            signals = list(signals) + [
                {
                    "kind": "traffic_up_events_down",
                    "check": "Review landing page offer, funnel friction, and event tracking without assuming query-level conversion attribution.",
                    "evidence": {
                        "sources": list(sources),
                        "clicks_change": clicks_change if aligned else None,
                        "sessions_change": sessions_change,
                        "key_events_change": _round_opt(events_change, 6),
                        "events_per_session_change_pp": _round_opt(eps_change * 100, 4) if eps_change is not None else None,
                    },
                }
            ]
            if action == "review":
                action = "review_value"

        ai_context = None
        if "ai_referrals" in data:
            export = data["ai_referrals"]
            if (export["authorized"] is not True or export["complete"] is not True or not aligned
                    or export["timezone"] != raw_gsc.get("timezone") or not export["timezone"]):
                raise ValueError("Unaligned referral periods")
            samples = []
            for name in ("previous","current"):
                wave = export[name]
                if any(wave[k]!=raw_gsc[name][k] for k in ("start","end")):
                    raise ValueError("Referral dates differ")
                item = wave["pages"].get(url)
                if item is None:
                    samples.append(None)
                    continue
                count, total = item["ai_sessions"],item["all_sessions"]
                if type(count) is not int or type(total) is not int or not 0<=count<=total<=10**15:
                    raise ValueError("Invalid referral denominator")
                samples.append(dict(ai_sessions=count, all_sessions=total, share=count/total if total else None))
            shares = [s["share"] if s else None for s in samples]
            ai_context = dict(previous=samples[0],current=samples[1],
                              share_delta_pp=round((shares[1]-shares[0])*100,4) if None not in shares else None,
                              causal=False)
        use_context = order == "business_context" and aligned

        enriched = {
            **({"ai_referrals": ai_context} if ai_context else {}),
            "page": url,
            "priority": task["priority"],
            "signals": signals,
            "verify": task["verify"],
            "action": action,
            "value": {
                "gsc": {
                    "previous_clicks": prev_clicks,
                    "current_clicks": curr_clicks,
                    "clicks_change": clicks_change,
                    "lost_clicks": lost_clicks_raw,
                    "previous_impressions": g_prev["impressions"] if g_prev is not None else None,
                    "current_impressions": g_curr["impressions"] if g_curr is not None else None,
                    "previous_ctr": _round_opt(g_prev["ctr"], 6) if g_prev is not None else None,
                    "current_ctr": _round_opt(g_curr["ctr"], 6) if g_curr is not None else None,
                },
                "ga4": {
                    "matched": ga4_matched,
                    "previous_sessions": prev_sessions,
                    "current_sessions": curr_sessions,
                    "sessions_change": sessions_change,
                    "sessions_change_pct": _pct_change(prev_sessions, curr_sessions),
                    "previous_key_events": _round_opt(prev_events, 6),
                    "current_key_events": _round_opt(curr_events, 6),
                    "key_events_change": _round_opt(events_change, 6),
                    "key_events_change_pct": _pct_change(prev_events, curr_events),
                    "previous_events_per_session": _round_opt(prev_eps, 6),
                    "current_events_per_session": _round_opt(curr_eps, 6),
                    "events_per_session_change": _round_opt(eps_change, 6),
                    "events_per_session_change_pp": _round_opt(eps_change * 100, 4) if eps_change is not None else None,
                    "events_per_session_change_pct": _pct_change(prev_eps, curr_eps),
                    "currency": uniform_currency,
                    "previous_revenue": _round_opt(prev_rev, 2),
                    "current_revenue": _round_opt(curr_rev, 2),
                    "revenue_change": _round_opt(rev_change, 2),
                    "revenue_change_pct": rev_change_pct,
                    "previous_revenue_per_session": _round_opt(prev_rps, 2),
                    "current_revenue_per_session": _round_opt(curr_rps, 2),
                },
                "traffic_up_events_down": flag,
                "traffic_up_events_down_sources": sources,
                "rank_basis": {
                    "lost_clicks": lost_clicks_raw,
                    "previous_key_events": _round_opt(prev_events, 6),
                    "current_key_events": _round_opt(curr_events, 6),
                    "currency": uniform_currency if revenue_comparable else None,
                    "previous_revenue": _round_opt(prev_rev, 2) if revenue_comparable else None,
                    "context_used": use_context,
                },
            },
        }
        tasks.append(enriched)
        sort_keys[url] = (
            lost_clicks_raw is None,
            -(lost_clicks_raw if lost_clicks_raw is not None else 0),
            prev_events is None,
            -(prev_events if prev_events is not None else 0),
            curr_events is None,
            -(curr_events if curr_events is not None else 0),
            (prev_rev is None) if revenue_comparable else False,
            -(prev_rev if (revenue_comparable and prev_rev is not None) else 0),
            url,
        )

    # Apply transparent opt-in ordering.
    revenue_used = False
    if order == "business_context":
        if aligned:
            tasks.sort(key=lambda t: sort_keys[t["page"]])
            revenue_used = revenue_comparable and any_revenue
            ranking = {
                "mode": "business_context",
                "applied": True,
                "rule": (
                    "lost_clicks desc (null last), then previous_key_events desc (null last), "
                    "then current_key_events desc (null last)"
                    + (", then previous_revenue desc (null last, uniform currency)" if revenue_used else "")
                    + ", then page asc."
                ),
                "reason": None,
                "revenue_used": revenue_used,
            }
        else:
            ranking = {
                "mode": "business_context",
                "applied": False,
                "rule": "Business-context ordering skipped due to alignment mismatches; original order preserved.",
                "reason": "alignment_mismatch",
                "revenue_used": False,
            }
    else:
        if not backlog_supplied:
            tasks.sort(
                key=lambda t: (
                    t["priority"] is None,
                    t["priority"] if t["priority"] is not None else 0,
                    t["value"]["gsc"]["lost_clicks"] is None,
                    -(t["value"]["gsc"]["lost_clicks"] if t["value"]["gsc"]["lost_clicks"] is not None else 0),
                    t["page"],
                )
            )
        ranking = {
            "mode": "default",
            "applied": False,
            "rule": (
                "Preserve supplied backlog order."
                if backlog_supplied
                else "GSC priority asc (null last), then lost_clicks desc (null last), then page asc."
            ),
            "reason": None,
            "revenue_used": False,
        }

    total_tasks = len(tasks)
    if limit is not None:
        tasks = tasks[:limit]

    task_urls = {t["page"] for t in base_tasks}
    ga4_urls = ga4["previous"]["pages"].keys() | ga4["current"]["pages"].keys()
    ga4_only_pages = len(ga4_urls - task_urls)

    return {
        "attribution": "page_level_only",
        "query_attribution": False,
        "periods": {
            "previous": {
                "gsc": {"start": gsc["previous"]["start"].isoformat(), "end": gsc["previous"]["end"].isoformat(), "days": gsc["previous"]["days"]},
                "ga4": {"start": ga4["previous"]["start"].isoformat(), "end": ga4["previous"]["end"].isoformat(), "days": ga4["previous"]["days"]},
                "aligned": period_aligned["previous"],
            },
            "current": {
                "gsc": {"start": gsc["current"]["start"].isoformat(), "end": gsc["current"]["end"].isoformat(), "days": gsc["current"]["days"]},
                "ga4": {"start": ga4["current"]["start"].isoformat(), "end": ga4["current"]["end"].isoformat(), "days": ga4["current"]["days"]},
                "aligned": period_aligned["current"],
            },
            "contiguous": contiguous,
            "gap_days": gap_days,
        },
        "checks": {
            "dates": {"status": date_status, "details": date_details},
            "timezone": {
                "status": tz_status,
                "gsc": _single_or_none(gsc_tzs),
                "ga4": _single_or_none(ga4_tzs),
                "details": tz_details,
            },
            "hostname": {
                "status": host_status,
                "gsc": _single_or_none(gsc_hosts),
                "ga4": _single_or_none(ga4_hosts),
                "details": host_details,
            },
            "channel": {
                "status": channel_status,
                "previous": channels["previous"],
                "current": channels["current"],
                "details": channel_details,
            },
            "currency": {
                "status": currency_status,
                "previous": _single_or_none(prev_currencies),
                "current": _single_or_none(curr_currencies),
                "details": currency_details,
            },
            "coverage": {
                "gsc": gsc_cov_summary,
                "ga4": ga4_cov_summary,
            },
        },
        "aligned": aligned,
        "mismatches": mismatches,
        "warnings": warnings,
        "ranking": ranking,
        "summary": {
            "tasks": len(tasks),
            "total_tasks": total_tasks,
            "matched_ga4_pages": matched_ga4_pages,
            "unmatched_gsc_pages": unmatched_gsc_pages,
            "ga4_only_pages": ga4_only_pages,
            "traffic_up_events_down_count": traffic_up_events_down_count,
        },
        "tasks": tasks,
        "limitations": [
            "Page-level join only; no query-level conversion or revenue attribution.",
            "Null values mean unknown or unaligned, never zero.",
            "GA4 key events and revenue reflect landing page sessions and are not causal proof of search ranking impact.",
        ],
    }
