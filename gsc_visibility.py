"""Pure, guarded generative AI visibility report from user-supplied aggregates."""

from datetime import date
import math
from urllib.parse import urlsplit

AI_DATA_START = "2026-05-18"
_TYPES = {
    "web": "web",
    "image": "image",
    "video": "video",
    "news": "news",
    "discover": "discover",
    "googlenews": "googleNews",
    "webmultimodal": "webMultimodal",
}
_AI_TYPES, _AI_DIMS = (
    frozenset({"web", "webMultimodal", "discover"}),
    frozenset({"page", "country", "device", "date"}),
)
_ALL_DIMS = _AI_DIMS | {"query", "searchAppearance", "brandedClassification", "hour"}
_AI_FILTERS, _DEVICES = (
    frozenset({"countries", "devices", "page"}),
    frozenset({"DESKTOP", "MOBILE", "TABLET"}),
)
_SCOPES, _MAX = {"overall": "overall", "generativeai": "generativeAi", "ai": "generativeAi"}, 500


def _norm(value):
    return value.lower().replace("_", "").replace("-", "").replace(" ", "")


def _is_count(value):
    return type(value) is int and 0 <= value <= 10**12


def _pct(curr, prev):
    return round((curr - prev) / prev * 100, 1) if prev else None


def _date(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("Date must be YYYY-MM-DD.")
    return date.fromisoformat(value)


def _text(value):
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise ValueError("Expected non-empty printable text.")
    return value.strip()


def _url(value):
    raw = _text(value)
    p = urlsplit(raw)
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password or p.fragment:
        raise ValueError("Expected http/https URL without credentials or fragment.")
    return raw


def _opt_count(raw, key):
    val = raw.get(key)
    if val is not None and not _is_count(val):
        raise ValueError(f"Invalid {key}.")
    return val


def _list(items, label, limit=_MAX):
    if not isinstance(items, list) or len(items) > limit:
        raise ValueError(f"{label} must be a list of up to {limit} items.")
    return items


def _filters(raw, is_ai):
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("Filters must be an object.")
    allowed = (
        _AI_FILTERS if is_ai else (_AI_FILTERS | {"query", "searchAppearance", "brandedClassification"})
    )
    if set(raw) - allowed:
        raise ValueError("Unsupported filter key for scope.")
    out = {}
    if "countries" in raw:
        items = raw["countries"]
        if not isinstance(items, list) or any(
            not isinstance(c, str) or len(c.strip()) != 3 or not c.strip().isalpha() for c in items
        ):
            raise ValueError("Countries must be 3-letter ISO alpha-3 codes.")
        out["countries"] = sorted({c.strip().lower() for c in items})
    if "devices" in raw:
        items = raw["devices"]
        if not isinstance(items, list) or any(
            not isinstance(d, str) or d.strip().upper() not in _DEVICES for d in items
        ):
            raise ValueError("Devices must be DESKTOP, MOBILE, or TABLET.")
        out["devices"] = sorted({d.strip().upper() for d in items})
    for key in set(raw) - {"countries", "devices"}:
        out[key] = _text(raw[key])
    return out


def _ctr(clicks, imps, caveats):
    if clicks is None or imps is None or imps == 0:
        return None
    if clicks > imps:
        caveats.add("clicks_exceed_impressions")
        return None
    return round(clicks / imps, 4)


def _scope(raw, expected, fallback_site, settled):
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("Scope payload must be an object.")
    is_ai = expected == "generativeAi"
    if "scope" in raw and (
        not isinstance(raw["scope"], str) or _SCOPES.get(_norm(raw["scope"])) != expected
    ):
        raise ValueError(f"Scope mismatch for {expected}.")
    st_raw = raw.get("search_type", "web")
    st = _TYPES.get(_norm(st_raw)) if isinstance(st_raw, str) else None
    if st is None or (is_ai and st not in _AI_TYPES):
        raise ValueError("Unsupported search_type for scope.")
    state = raw.get("data_state")
    if state is not None and (not isinstance(state, str) or state.lower() not in ("all", "final")):
        raise ValueError("data_state must be all or final.")
    state = state.lower() if state else None
    agg = raw.get("aggregation")
    if agg is not None and agg not in ("auto", "byProperty", "byPage"):
        raise ValueError("aggregation must be auto, byProperty, or byPage.")
    dims = raw.get("dimensions") or []
    if (
        not isinstance(dims, list)
        or any(not isinstance(d, str) for d in dims)
        or len(dims) != len(set(dims))
    ):
        raise ValueError("dimensions must be distinct strings.")
    if set(dims) - (_AI_DIMS if is_ai else _ALL_DIMS) or ("searchAppearance" in dims and len(dims) > 1):
        raise ValueError("Unsupported dimension for scope.")
    start_s, end_s = raw.get("start"), raw.get("end")
    start_d, end_d = _date(start_s), _date(end_s)
    if start_d > end_d:
        raise ValueError("start must be on or before end.")
    capped = raw.get("capped", False)
    if type(capped) is not bool:
        raise ValueError("capped must be boolean.")
    clicks, imps = _opt_count(raw, "clicks"), _opt_count(raw, "impressions")
    caveats = {"ai_position_ignored"} if is_ai and raw.get("position") is not None else set()
    return {
        "site_url": _text(raw["site_url"]) if raw.get("site_url") is not None else fallback_site,
        "start": start_s,
        "end": end_s,
        "days": (end_d - start_d).days + 1,
        "search_type": st,
        "data_state": state,
        "aggregation": agg,
        "filters": _filters(raw.get("filters"), is_ai),
        "dimensions": sorted(dims),
        "clicks": clicks,
        "impressions": imps,
        "ctr": _ctr(clicks, imps, caveats),
        "capped": capped,
        "unsettled": (state == "all" and end_s > settled) if settled and state else None,
        "caveats": caveats,
    }


def _shared_guards(a, b, is_ai):
    guards = [
        f"{k}_mismatch"
        for k in ("site_url", "search_type", "data_state", "aggregation", "filters", "dimensions")
        if a[k] != b[k]
    ]
    if a["capped"] or b["capped"]:
        guards.append("capped_scope")
    if None in (a["clicks"], a["impressions"], b["clicks"], b["impressions"]):
        guards.append("missing_metrics")
    if is_ai and (a["start"] < AI_DATA_START or b["start"] < AI_DATA_START):
        guards.append("pre_ai_data_start")
    return guards


def _eval_period(raw, fallback_site, settled):
    if not isinstance(raw, dict):
        raise ValueError("Period entry must be an object.")
    overall, ai = (
        _scope(raw.get("overall"), "overall", fallback_site, settled),
        _scope(raw.get("generativeAi"), "generativeAi", fallback_site, settled),
    )
    guards, caveats = [], set()
    for label, s in (("overall", overall), ("ai", ai)):
        if s is None:
            guards.append(f"missing_{label}")
            continue
        caveats.update(s["caveats"])
        if s["unsettled"] is True:
            caveats.add("unsettled_days")
        if s["data_state"] is None:
            caveats.add("data_state_unspecified")
        if s["aggregation"] == "byPage" or "page" in s["dimensions"]:
            caveats.add("page_aggregation_counts_per_page")
        if s["dimensions"]:
            caveats.add("dimensional_rows_may_omit_anonymized")
    trad = share = None
    if overall and ai:
        guards.extend(_shared_guards(overall, ai, True))
        if (overall["start"], overall["end"]) != (ai["start"], ai["end"]):
            guards.append("period_misaligned")
        if None not in (
            overall["clicks"],
            ai["clicks"],
            overall["impressions"],
            ai["impressions"],
        ) and (ai["clicks"] > overall["clicks"] or ai["impressions"] > overall["impressions"]):
            guards.append("ai_exceeds_overall")
        if not guards:
            tc, ti = overall["clicks"] - ai["clicks"], overall["impressions"] - ai["impressions"]
            trad = {"clicks": tc, "impressions": ti, "ctr": _ctr(tc, ti, caveats)}
            share = {
                "clicks": round(ai["clicks"] / overall["clicks"], 4) if overall["clicks"] else None,
                "impressions": round(ai["impressions"] / overall["impressions"], 4)
                if overall["impressions"]
                else None,
            }
            caveats.add("traditional_is_arithmetic_residual")
    pub = lambda s: None if s is None else {k: v for k, v in s.items() if k != "caveats"}
    return {
        "compatible": not guards,
        "guards": sorted(set(guards)),
        "caveats": sorted(caveats),
        "overall": pub(overall),
        "generativeAi": pub(ai),
        "traditional": trad,
        "ai_share": share,
    }


def _trend(prev, curr, is_ai, tp=None, tc=None, _use_override=False):
    if prev is None or curr is None:
        return {"comparable": False, "guards": ["missing_period"], "caveats": []}
    guards, caveats = _shared_guards(prev, curr, is_ai), []
    if (
        prev["unsettled"] is not None
        and curr["unsettled"] is not None
        and prev["unsettled"] != curr["unsettled"]
    ):
        guards.append("unequal_settlement")
    elif prev["unsettled"] and curr["unsettled"]:
        caveats.append("both_unsettled")
    if prev["days"] != curr["days"]:
        caveats.append("unequal_period_lengths")
    override = _use_override or tp is not None or tc is not None
    if override and (tp is None or tc is None):
        guards.append("incompatible_denominators")
    if guards:
        return {"comparable": False, "guards": sorted(set(guards)), "caveats": caveats}
    a, b = (tp, tc) if override else (prev, curr)
    pd, cd = prev["days"], curr["days"]
    return {
        "comparable": True,
        "guards": [],
        "caveats": caveats,
        "days": [pd, cd],
        "clicks_diff": b["clicks"] - a["clicks"],
        "clicks_pct": _pct(b["clicks"], a["clicks"]),
        "impressions_diff": b["impressions"] - a["impressions"],
        "impressions_pct": _pct(b["impressions"], a["impressions"]),
        "ctr_pp": round((b["ctr"] - a["ctr"]) * 100, 2) if None not in (a["ctr"], b["ctr"]) else None,
        "per_day_clicks": [round(a["clicks"] / pd, 2), round(b["clicks"] / cd, 2)],
        "per_day_clicks_pct": _pct(b["clicks"] / cd, a["clicks"] / pd),
        "per_day_impressions": [round(a["impressions"] / pd, 2), round(b["impressions"] / cd, 2)],
        "per_day_impressions_pct": _pct(b["impressions"] / cd, a["impressions"] / pd),
    }


def _citations(items):
    if items is None:
        return {
            "provided": False,
            "derived_from_gsc": False,
            "observations": [],
            "by_source": [],
            "note": "No independent citation observations provided. GSC generativeAi data does not report citations.",
        }
    obs, grouped = [], {}
    for row in _list(items, "citations"):
        if not isinstance(row, dict):
            raise ValueError("Citation observation must be an object.")
        src, day = _text(row.get("source")).lower(), _date(row.get("observed_on")).isoformat()
        prompts, cited = _opt_count(row, "prompt_count"), _opt_count(row, "cited_count")
        if not prompts or cited is None or cited > prompts:
            raise ValueError("Invalid citation counts.")
        entry = {
            "source": src,
            "observed_on": day,
            "prompt_count": prompts,
            "cited_count": cited,
            "citation_rate": round(cited / prompts, 4),
            **({"url": _url(row["url"])} if row.get("url") is not None else {}),
        }
        obs.append(entry)
        g = grouped.setdefault(
            src, {"source": src, "prompt_count": 0, "cited_count": 0, "observations": 0}
        )
        g["prompt_count"] += prompts
        g["cited_count"] += cited
        g["observations"] += 1
    by_source = [
        {**g, "citation_rate": round(g["cited_count"] / g["prompt_count"], 4)}
        for _, g in sorted(grouped.items())
    ]
    return {
        "provided": bool(obs),
        "source_type": "user_provided_independent_observation",
        "derived_from_gsc": False,
        "observations": obs,
        "by_source": by_source,
        "note": "Sample-based user-provided observations only; not a GSC metric.",
    }


def _referrals(items, cur_range):
    if items is None:
        return {
            "provided": False,
            "derived_from_gsc": False,
            "by_source": [],
            "total_visits": None,
            "caveats": [],
            "note": "No AI referral visits provided. GSC omits non-Google AI referrals and dark traffic.",
        }
    seen, grouped, caveats, total = set(), {}, set(), 0
    for row in _list(items, "referrals"):
        if not isinstance(row, dict):
            raise ValueError("Referral entry must be an object.")
        src, start_s, end_s = _text(row.get("source")).lower(), row.get("start"), row.get("end")
        if _date(start_s) > _date(end_s):
            raise ValueError("Referral start must be on or before end.")
        visits = _opt_count(row, "visits")
        if visits is None:
            raise ValueError("Referral requires non-negative integer visits.")
        period = _text(row["period"]) if row.get("period") is not None else None
        key = (src, start_s, end_s, period)
        if key in seen:
            raise ValueError("Duplicate referral entry.")
        seen.add(key)
        events = row.get("key_events")
        if events is not None and (
            isinstance(events, bool)
            or type(events) not in (int, float)
            or events < 0
            or not math.isfinite(events)
        ):
            raise ValueError("Invalid key_events.")
        if cur_range and (start_s, end_s) != cur_range:
            caveats.add("referral_window_differs_from_gsc_current")
        total += visits
        g = grouped.setdefault(
            src, {"source": src, "visits": 0, "key_events": 0.0, "has_events": True, "windows": set()}
        )
        g["visits"] += visits
        g["windows"].add((start_s, end_s))
        g["has_events"] = g["has_events"] and events is not None
        if events is not None:
            g["key_events"] += float(events)
    by_source = [
        {
            "source": g["source"],
            "visits": g["visits"],
            "key_events": round(g["key_events"], 4) if g["has_events"] else None,
            "windows": [list(w) for w in sorted(g["windows"])],
        }
        for _, g in sorted(grouped.items())
    ]
    caveats.add("excludes_dark_traffic_and_unclicked_mentions")
    return {
        "provided": bool(by_source),
        "source_type": "user_provided_analytics",
        "derived_from_gsc": False,
        "by_source": by_source,
        "total_visits": total if by_source else None,
        "caveats": sorted(caveats),
        "note": "Do not merge analytics referral visits with GSC clicks.",
    }


def _content_hints(items, as_of_s, stale_days):
    if items is None:
        return {
            "provided": False,
            "as_of": as_of_s,
            "items": [],
            "note": "Editorial hygiene hints only; not citation predictions.",
        }
    if type(stale_days) is not int or stale_days < 1:
        raise ValueError("Invalid stale_after_days.")
    as_of = _date(as_of_s) if as_of_s else None
    flags = (
        ("has_author", "missing_author_attribution"),
        ("has_primary_sources", "missing_primary_sources"),
        ("has_structured_data", "missing_structured_data"),
        ("has_answer_summary", "missing_answer_summary"),
    )
    out = []
    for row in _list(items, "content"):
        if not isinstance(row, dict):
            raise ValueError("Content item must be an object.")
        url = _url(row.get("url"))
        dates = [_date(row[k]) for k in ("last_modified", "last_reviewed") if row.get(k) is not None]
        fresh, words, hints, age = (
            (max(dates) if dates else None),
            _opt_count(row, "word_count"),
            [],
            None,
        )
        if fresh is None:
            hints.append("missing_freshness_date")
        elif as_of is None:
            hints.append("reference_date_missing")
        else:
            age = (as_of - fresh).days
            if age < 0:
                hints.append("future_freshness_date")
            elif age > stale_days:
                hints.append("stale_content")
        if words is not None and words < 300:
            hints.append("thin_content_hint")
        for field, code in flags:
            val = row.get(field)
            if val is not None and type(val) is not bool:
                raise ValueError(f"{field} must be boolean.")
            if val is False:
                hints.append(code)
        out.append(
            {
                "url": url,
                "effective_date": fresh.isoformat() if fresh else None,
                "age_days": age,
                "hints": hints,
            }
        )
    return {
        "provided": bool(out),
        "as_of": as_of_s,
        "stale_after_days": stale_days,
        "items": out,
        "note": "Editorial hygiene hints only; they do not predict or guarantee AI inclusion or citations.",
    }


def visibility(data):
    """Build a guarded generative AI visibility report from aggregated JSON input."""
    if not isinstance(data, dict):
        raise ValueError("Input must be a JSON object.")
    site = _text(data["site_url"]) if data.get("site_url") is not None else None
    settled = (
        _date(data["settled_through"]).isoformat() if data.get("settled_through") is not None else None
    )
    periods = data.get("periods")
    if not isinstance(periods, dict) or "current" not in periods:
        raise ValueError("periods.current is required.")
    cur = _eval_period(periods["current"], site, settled)
    prev = (
        _eval_period(periods["previous"], site, settled)
        if periods.get("previous") is not None
        else None
    )
    trends = None
    if prev is not None:
        t_all = _trend(prev["overall"], cur["overall"], False)
        t_ai = _trend(prev["generativeAi"], cur["generativeAi"], True)
        t_tr = _trend(
            prev["overall"], cur["overall"], True, prev["traditional"], cur["traditional"], True
        )
        share_pp = None
        if t_all["comparable"] and t_ai["comparable"] and prev["compatible"] and cur["compatible"]:
            pa, ca = prev["ai_share"], cur["ai_share"]
            share_pp = {
                f"{m}_pp": round((ca[m] - pa[m]) * 100, 2) if None not in (pa[m], ca[m]) else None
                for m in ("clicks", "impressions")
            }
        trends = {
            "overall": t_all,
            "generativeAi": t_ai,
            "traditional": t_tr,
            "ai_share_delta_pp": share_pp,
        }
    cur_range = (cur["overall"]["start"], cur["overall"]["end"]) if cur["compatible"] else None
    as_of = (
        data["as_of"]
        if data.get("as_of") is not None
        else (settled or (cur_range[1] if cur_range else None))
    )
    if as_of is not None:
        _date(as_of)
    stale_days = 180 if data.get("stale_after_days") is None else data["stale_after_days"]
    guarded = (
        not cur["compatible"]
        or (prev is not None and not prev["compatible"])
        or (
            trends is not None
            and not all(trends[k]["comparable"] for k in ("overall", "generativeAi", "traditional"))
        )
    )
    return {
        "site_url": site,
        "status": "guarded" if guarded else "reported",
        "settled_through": settled,
        "periods": {"current": cur, **({"previous": prev} if prev is not None else {})},
        "trends": trends,
        "citations": _citations(data.get("citations")),
        "referrals": _referrals(data.get("referrals"), cur_range),
        "content": _content_hints(data.get("content"), as_of, stale_days),
        "limitations": {
            "ai_data_start": AI_DATA_START,
            "distinct_ai_surfaces": "unavailable",
            "ai_positions": None,
            "ai_queries": None,
            "visibility_score": None,
            "citations_inferred_from_gsc": False,
        },
    }

def geo(data):
    """Compare independently observed answers. No prompt or response text is needed."""
    from collections import Counter
    if data.get("authorized") is not True:
        raise ValueError("Authorized observations required")
    own=_text(data["domain"]).lower()
    if urlsplit(_url("https://"+own)).hostname!=own:
        raise ValueError("Expected a domain")
    brand=_text(data["brand"]).casefold()
    periods=[_date(data[key]) for key in ("previous","current")]
    if periods[0]>=periods[1]:
        raise ValueError("Choose consecutive observation dates in order")
    cohorts={}
    for row in _list(data["observations"],"observations", 500000):
        key=tuple(_text(row[k]).casefold() for k in ("source","model","locale","device"))
        day=_date(row["date"])
        prompt=_text(row["prompt_id"])
        pair=cohorts.setdefault(key,({},{}))
        bucket=pair[periods.index(day)]
        if prompt in bucket:
            raise ValueError("Duplicate observation")
        links=set()
        for value in _list(row["citations"],"citations"):
            parsed=urlsplit(_url(value))
            links.add((parsed.hostname.lower(),parsed._replace(query="",fragment="").geturl()))
        mentions={_text(m).casefold() for m in _list(row["mentions"],"mentions")}
        bucket[prompt]=(links,brand in mentions,_text(row["topic"]))
    panels=[]
    for key,(before,after) in sorted(cohorts.items()):
        common=sorted(before.keys() & after.keys())
        if any(before[k][2]!=after[k][2] for k in common):
            raise ValueError("Topic changed for a matched prompt")
        def summarize(rows):
            pages=Counter()
            gaps=Counter()
            cited=mentioned=0
            for k in common:
                links,seen,topic=rows[k]
                ours={url for host,url in links if host==own or host.endswith("."+own)}
                pages.update(ours)
                mentioned+=seen
                cited+=bool(ours)
                if not ours:
                    gaps.update({(topic,h) for h,_ in links})
            return dict(cited=cited,mentions=mentioned,
                citation_rate=cited/len(common) if common else None,
                mention_rate=mentioned/len(common) if common else None,
                cited_pages=dict(sorted(pages.items())),
                external_only=[dict(topic=t,domain=h,prompts=n) for (t,h),n in sorted(gaps.items(),key=lambda item:(-item[1],item[0]))[:50]])
        previous,current=summarize(before),summarize(after)
        panels.append(dict(source=key[0],model=key[1],locale=key[2],device=key[3],
            matched=len(common),unmatched=len(before.keys() ^ after.keys()),
            previous=previous,current=current,
            mention_delta_pp=round(100*(current["mention_rate"]-previous["mention_rate"]),3) if common else None,
            citation_delta_pp=round(100*(current["citation_rate"]-previous["citation_rate"]),3) if common else None))
    return dict(domain=own,brand=brand,previous=data["previous"],current=data["current"],panels=panels,
        status="observed" if any(p["matched"] for p in panels) else "insufficient_data",
        inferred=False,requests=0)

def geo_history(data):
    """Adjacent matched panels and explicit missing waves from authorized inputs."""
    from collections import defaultdict

    dates = data["dates"]
    if (not isinstance(dates,list) or not 1 <= len(dates) <= 366
            or dates != sorted(set(dates)) or any(_date(d).isoformat()!=d for d in dates)):
        raise ValueError("Expected 1..366 ordered observation dates")
    if data.get("authorized") is not True:
        raise ValueError("Authorized observations required")
    own = _text(data["domain"]).casefold()
    if urlsplit(_url("https://" + own)).hostname != own:
        raise ValueError("Expected a domain")
    _text(data["brand"])
    waves = {day: [] for day in dates}
    series = defaultdict(dict)
    for row in _list(data["observations"],"observations", 500000):
        key = tuple(_text(row[k]).casefold() for k in ("source","model","locale","device"))
        identity = (*key, _text(row["prompt_id"]))
        day = row["date"]
        if day not in waves or day in series[identity]:
            raise ValueError("Duplicate or out-of-window observation")
        if series[identity] and next(iter(series[identity].values())) != row["topic"]:
            raise ValueError("Topic changed")
        series[identity][day] = row["topic"]
        if len(dates) == 1:
            for url in _list(row["citations"], "citations"):
                _url(url)
            for name in _list(row["mentions"], "mentions"):
                _text(name)
        waves[day].append(row)
    if len(series)*len(dates)>500000:
        raise ValueError("Narrow the observation window")
    trend = []
    for start, end in zip(dates, dates[1:]):
        window = geo(dict(data, previous=start, current=end, observations=waves[start]+waves[end]))
        for panel in window["panels"]:
            before, after = (set(panel[period]["cited_pages"]) for period in ("previous","current"))
            panel.update(gained_pages=sorted(after-before), lost_pages=sorted(before-after))
        trend.append(window)
    gaps = [dict(source=k[0], model=k[1], locale=k[2], device=k[3], prompt_id=k[4],
                 missing=[day for day in dates if day not in observed])
            for k,observed in sorted(series.items()) if len(observed)<len(dates)]
    return dict(windows=trend, gaps=gaps, observations=len(data["observations"]),
                expected=len(series)*len(dates), requests=0, inferred=False)

def citation_interval(count, n):
    """Descriptive 95% Wilson interval for a binomial proportion."""
    if not n:
        return None
    from statistics import NormalDist
    z = NormalDist().inv_cdf(0.975)
    p = count/n
    center = p + z*z/(2*n)
    width = z*math.sqrt((p*(1-p)+z*z/(4*n))/n)
    return [round((center + sign*width)/(1+z*z/n),6) for sign in (-1,1)]


def geo_track(data):
    """Evaluate a predeclared panel including prompts that never returned."""
    fields = ("source", "model", "locale", "device", "prompt_id")

    def key(row):
        return tuple(_text(row[f]).casefold() for f in fields[:-1]) + (_text(row["prompt_id"]),)

    schedule = _list(data["schedule"], "schedule", 5000)
    def topic(row):
        return " ".join(_text(row["topic"]).casefold().split())

    planned = {key(row): topic(row) for row in schedule}
    data = dict(data, observations=[dict(row, topic=topic(row))
                                  for row in _list(data["observations"], "observations", 500000)])
    rivals = _list(data["competitors"], "competitors")
    limit = data.get("competitor_limit",5)
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("Expected competitor_limit in 1..20")
    if (not planned or len(planned) != len(schedule) or len(rivals) > limit
            or len(planned) * len(data["dates"]) * (1 + len(rivals)) > 500000):
        raise ValueError("Invalid or oversized schedule")
    aliases = data.get("verified_aliases", {})
    if not isinstance(aliases, dict) or len(aliases)>5000:
        raise ValueError("Expected verified URL map")
    own = _text(data["domain"]).casefold()
    def ours(parsed):
        return parsed.hostname == own or parsed.hostname.endswith("." + own)
    from gsc_page import normalize_url
    canonical = {normalize_url(_url(k)): normalize_url(_url(v)) for k, v in aliases.items()}
    if len(canonical) != len(aliases):
        raise ValueError("Duplicate alias")
    aliases = canonical

    def identity_url(value):
        url = normalize_url(_url(value))
        return aliases.get(url, url)

    for source, dest in aliases.items():
        left, right = urlsplit(_url(source)), urlsplit(_url(dest))
        if (not ours(left) or not ours(right) or right.scheme != "https" or left.query or right.query
                or dest in aliases):
            raise ValueError("Use direct verified first-party aliases")
    for row in data["observations"]:
        row["citations"] = [identity_url(url) for url in _list(row["citations"], "citations")]
    history = geo_history(data)
    observed = set()
    prompts = {}
    for row in data["observations"]:
        identity = key(row)
        if identity[0] in ("openai-api","gemini-api"):
            import re
            checksum = row.get("prompt_sha256","")
            if (not re.fullmatch("[0-9a-f]{64}",checksum)
                    or prompts.setdefault(identity,checksum) != checksum):
                raise ValueError("Prompt changed. Use a new prompt ID")
        if planned.get(identity) != row["topic"]:
            raise ValueError("Unscheduled prompt or topic")
        observed.add(identity)
    for identity in sorted(planned.keys() - observed):
        history["gaps"].append(dict(zip(fields, identity), missing=data["dates"]))
    history["expected"] = len(planned) * len(data["dates"])
    history["missing"] = history["expected"] - history["observations"]
    history["competitors"] = []
    domains = {_text(data["domain"]).lower()}
    if any(d.endswith(".") for d in domains):
        raise ValueError("Use canonical host names")
    for rival in rivals:
        domain = _text(rival["domain"]).lower()
        if (domain.endswith(".") or any(domain == other or domain.endswith("."+other)
                or other.endswith("."+domain) for other in domains)):
            raise ValueError("Overlapping domain attribution")
        domains.add(domain)
        comparison = geo_history(dict(data, domain=domain, brand=rival["brand"]))
        history["competitors"].append(dict(domain=domain, windows=comparison["windows"]))
    from collections import Counter
    daily = {}
    brands = {_text(item["brand"]).casefold(): _text(item["domain"]).casefold() for item in [data, *rivals]}
    if len(brands) != len(rivals) + 1:
        raise ValueError("Ambiguous brand")
    shares = {}
    citations = {}
    gaps = []
    gap_count = 0
    for row in data["observations"]:
        k = (row["date"], *key(row)[:4])
        mentions = {_text(m).casefold() for m in _list(row["mentions"], "mentions")}
        shares.setdefault(k, Counter()).update(brands[b] for b in mentions if b in brands)
        sources = {urlsplit(url).hostname for url in row["citations"]}
        citations.setdefault(k, Counter()).update(sources)
        own_hit = any(host==own or host.endswith("."+own) for host in sources)
        if not own_hit:
            rival_urls = sorted({u for u in row["citations"] if any(
                urlsplit(u).hostname==d or urlsplit(u).hostname.endswith("."+d) for d in domains-{own})})
            if rival_urls:
                gap_count += 1
                if len(gaps)<200:
                    gaps.append(dict(date=row["date"],prompt_id=row["prompt_id"],source=k[1],
                                     model=k[2],locale=k[3],device=k[4],rival_urls=rival_urls[:10],
                                     brand_mentioned=_text(data["brand"]).casefold() in mentions,
                                     answer_sha256=row.get("answer_sha256")))
        counts = daily.setdefault(k, Counter())
        counts["cited_answers"] += int(any(host == own or host.endswith("."+own) for host in sources))
        counts["samples"] += 1
        label = row.get("sentiment")
        if label is None:
            label = "unknown"
        if label not in ("positive", "negative", "neutral", "unknown"):
            raise ValueError("Unknown annotation")
        counts[label] += 1
        cost = row.get("cost_microusd")
        if cost is not None:
            if not _is_count(cost):
                raise ValueError("Invalid cost")
            counts["priced"] += 1
            counts["cost_microusd"] += cost
    history["citation_gaps"] = dict(count=gap_count, sample=gaps)
    history["daily"] = []
    expected = Counter(identity[:4] for identity in planned)
    for day in data["dates"]:
        for cohort in expected:
            daily.setdefault((day, *cohort), Counter())
            shares.setdefault((day, *cohort), Counter())
    prior = {}
    history["alerts"] = []
    for k, counts in sorted(daily.items()):
        counts.setdefault("samples", 0)
        size = expected[k[1:]]
        rates = {d: shares[k][d]/counts["samples"] if counts["samples"] else None for d in sorted(domains)}
        counts.setdefault("cited_answers", 0)
        volume = counts["samples"]
        rate = counts["cited_answers"]/volume if volume else None
        before = prior.get(k[1:])
        comparable = volume == size and before and before[1] == size and (_date(k[0])-_date(before[0])).days == 1
        delta = round(100*(rate-before[2]), 3) if comparable else None
        interval = citation_interval(counts["cited_answers"],volume)
        if delta is not None and size >= 10 and delta <= -20:
            history["alerts"].append(dict(zip(("date", *fields[:4]), k), code="citation_drop",
                                          delta_pp=delta, prompts=size, intervals_separate=interval[1]<before[3][0]))
        prior[k[1:]] = (k[0],volume,rate,interval)
        total = sum(shares[k].values())
        share = {d: round(shares[k][d]/total, 6) if total else None for d in sorted(domains)}
        history["daily"].append(dict(zip(("date", *fields[:4]), k), **counts,
                                    mention_share=share, tracked_mentions=total, planned=size,
                                    citation_rate=rate, citation_delta_pp=delta, citation_interval=interval,
                                    sources=dict(citations.get(k, Counter()).most_common(20)),
                                    unpriced=volume-counts["priced"],
                                    coverage=counts["samples"]/size, prompt_rate=rates,
                                    partial=counts["samples"] < size))
    if "organic_leads" in data:
        leads = data["organic_leads"]
        if (not isinstance(leads, dict) or leads.get("authorized") is not True or _text(leads["domain"]).casefold() != own or leads["channel"] != "Organic Search"
                or leads["timezone"] != data["timezone"] or not _text(data["timezone"])):
            raise ValueError("Lead scope mismatch")
        cited = Counter((row["date"], url) for row in data["observations"]
                        for url in set(row["citations"]) if ours(urlsplit(url)) and not urlsplit(url).query)
        seen = set()
        joined = []
        for item in _list(leads["rows"], "leads", 100000):
            lead_key = item["date"], identity_url(item["page"])
            if (lead_key in seen or lead_key[0] not in data["dates"] or not ours(urlsplit(lead_key[1]))
                    or urlsplit(lead_key[1]).query or not _is_count(item["qualified_leads"])):
                raise ValueError("Invalid aggregate lead row")
            seen.add(lead_key)
            if lead_key in cited:
                joined.append(dict(date=lead_key[0], page=lead_key[1], cited_answers=cited[lead_key],
                                   organic_leads=item["qualified_leads"]))
        history["co_observations"] = dict(rows=joined, unmatched=len(seen)-len(joined), causal=False)
    if "market" in data:
        from gsc_competition import market_history
        if data["market"]["own_domain"].casefold() != own:
            raise ValueError("Market domain mismatch")
        market = market_history(data["market"])
        hits = Counter()
        samples = Counter()
        for row in data["observations"]:
            if key(row)[2:4] == (market["locale"].casefold(),market["device"].casefold()):
                samples[row["date"]] += 1
                hits.update((row["date"],url) for url in set(row["citations"]))
        expected_size = sum(k[2:4]==(market["locale"].casefold(),market["device"].casefold()) for k in planned)
        joined = []
        for series in market["series"]:
            for day, point in series["points"].items():
                if not point["url"] or not samples[day]:
                    continue
                url = identity_url(point["url"])
                joined.append(dict(day=day, url=url, host=series["host"], own=series["host"] == own, keyword=series["keyword"], rank=point["rank"],
                                   cited_answers=hits[day,url], samples=samples[day],
                                   partial=samples[day]!=expected_size))
        anchors = {(r["day"],r["keyword"]):r for r in joined if r["own"]}
        for rival in joined:
            anchor = anchors.get((rival["day"],rival["keyword"]))
            if anchor and not rival["own"]:
                rival["rank_advantage"] = anchor["rank"]-rival["rank"]
                rival["citation_advantage"] = rival["cited_answers"]-anchor["cited_answers"]
        history["market"] = dict(rows=joined, stale=market["stale"], provider=market["provider"], locale=market["locale"],
                                 device=market["device"], causal=False, aligned=bool(joined))
    history["baseline_only"] = len(data["dates"]) == 1
    history["provenance"] = "authorized_observations"
    unmatched = []
    if "market" in history:
        days = set(data["dates"]) | {r["date"] for r in market["timeline"]}
        unmatched = sorted(days - {r["day"] for r in history["market"]["rows"]})
        history["market"]["unmatched_days"] = unmatched
    history["blocking"] = int(bool(history["missing"] or unmatched)
                              or history.get("market", {}).get("stale",False)
                              or not history.get("market", {}).get("aligned", True))
    return history

def _merge_geo(panel, batches):
    """Merge authorized daily deltas without overwriting earlier evidence."""
    index = {}
    names = {}
    for item in [panel,*panel["competitors"]]:
        aliases=item.get("brand_aliases",[])
        if not isinstance(aliases,list) or len(aliases)>20:
            raise ValueError("Expected up to 20 aliases")
        for name in [item["brand"], *aliases]:
            name=_text(name).casefold()
            if not name or len(name)>150 or names.setdefault(name,item["brand"])!=item["brand"]:
                raise ValueError("Ambiguous alias")
    dates = set(panel["dates"])
    from itertools import chain
    if panel.get('authorized') is not True or len(dates) != len(panel['dates']):
        raise ValueError('Invalid base panel')
    for batch in chain([panel], batches):
        if (batch.get("authorized") is not True or any(_text(batch[k]).casefold() != _text(panel[k]).casefold()
                for k in ("domain", "brand"))):
            raise ValueError("Panel scope mismatch")
        for row in _list(batch["observations"], "observations", 500000):
            row = dict(row, topic=" ".join(_text(row["topic"]).casefold().split()))
            for field in ("source", "model", "locale", "device"):
                row[field] = _text(row[field]).casefold()
            key = tuple(_text(row[k]) for k in ("date","source","model","locale","device","prompt_id"))
            if "answer" in row:
                import re
                answer = row.pop("answer")
                if "mentions" in row or not isinstance(answer,str) or not answer.strip() or len(answer)>50000:
                    raise ValueError("Use either a bounded answer or mentions")
                import hashlib
                row["answer_sha256"] = hashlib.sha256(answer.encode()).hexdigest()
                row["mentions"] = [brand for name,brand in names.items()
                                   if re.search(r"(?<!\w)"+re.escape(name)+r"(?!\w)",answer,re.I)]
            row["mentions"] = sorted({_text(m).casefold() for m in _list(row["mentions"],"mentions")})
            if row.get("sentiment") is None:
                row.pop("sentiment", None)
            if key in index and index[key] != row:
                raise ValueError("Conflicting observation")
            index[key] = row
            dates.add(key[0])
            if len(index) > 500000 or len(dates)>366:
                raise ValueError("Oversized import")
    start, end = _date(min(dates)), _date(max(dates))
    if (end-start).days >= 366:
        raise ValueError("Use a rolling year")
    merged = dict(panel, dates=[date.fromordinal(day) for day in range(start.toordinal(),end.toordinal()+1)],
                  observations=list(index.values()))
    merged["dates"] = [day.isoformat() for day in merged["dates"]]
    return merged


def geo_import(panel, batches):
    merged = _merge_geo(panel, batches)
    geo_track(merged)
    return merged

def geo_inbox(panel, folder, through):
    """Rebuild a rolling panel from immutable authorized batches."""
    from gsc_release import strict_json
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Expected a private export directory")
    end = _date(through)
    if not panel["dates"] or end < _date(max(panel["dates"])):
        raise ValueError("Choose a report date on or after the baseline")
    files = sorted(folder.glob("*.json"))
    if (len(files)>366 or any(f.is_symlink() or not f.is_file() for f in files)
            or sum(f.stat().st_size for f in files)>100_000_000):
        raise ValueError("Use a bounded directory of regular files")
    import hashlib, json
    expected = panel.get("inbox_sha256")
    if expected is not None and (not isinstance(expected,dict) or set(expected)!={p.name for p in files}):
        raise ValueError("Unexpected inbox file set")
    hashes = {}
    def load():
        for path in files:
            raw = path.read_bytes()
            hashes[path.name] = hashlib.sha256(raw).hexdigest()
            if expected is not None and expected[path.name]!=hashes[path.name]:
                raise ValueError("Inbox digest mismatch")
            batch = strict_json(raw)
            if any(_date(row["date"])>end for row in batch["observations"]):
                raise ValueError("Future export")
            yield batch
    merged = _merge_geo(dict(panel, dates=sorted(set(panel["dates"]) | {through})), load())
    result = geo_track(merged)
    result["inbox_sha256"] = hashes
    result["panel_sha256"] = hashlib.sha256(json.dumps(merged, sort_keys=True).encode()).hexdigest()
    return result
