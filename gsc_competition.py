"""Offline competitive SEO analysis from authorized third-party exports."""

from collections import Counter
from datetime import date
import math
import re
from urllib.parse import urlsplit

PROVIDERS = ("dataforseo", "ahrefs", "semrush")
DEVICES = ("desktop", "mobile", "tablet", "all")
HOST_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+")
LOCALE_RE = re.compile(r"[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})?")
CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")
INTENT_MAP = {
    "i": "informational",
    "informational": "informational",
    "c": "commercial",
    "commercial": "commercial",
    "t": "transactional",
    "transactional": "transactional",
    "n": "navigational",
    "navigational": "navigational",
    "local": "local",
}
INTENT_SCORE = {
    "transactional": 15,
    "commercial": 12,
    "local": 10,
    "mixed": 10,
    "informational": 6,
    "navigational": 4,
    "unknown": 5,
}
KIND_ORDER = {"lost_keyword": 0, "content_gap": 1, "keyword_gap": 2, "backlink_gap": 3}
DEFAULT_BUDGET = {
    "max_cost_usd": 50.0,
    "max_credits": 10000.0,
    "max_rows": 5000,
    "max_findings": 20,
    "max_age_days": 30,
}
HARD_MAX_ROWS, HARD_MAX_FINDINGS = 20000, 100

KW_MAP = {
    "dataforseo": {
        "keyword": ("keyword_data.keyword", "keyword"),
        "position": (
            "ranked_serp_element.serp_item.rank_absolute",
            "rank_absolute",
            "rank_group",
            "position",
        ),
        "prev_position": (
            "ranked_serp_element.serp_item.rank_changes.previous_rank_absolute",
            "previous_rank_absolute",
            "prev_rank",
            "previous_position",
        ),
        "volume": ("keyword_data.keyword_info.search_volume", "search_volume"),
        "difficulty": (
            "keyword_data.keyword_properties.keyword_difficulty",
            "keyword_difficulty",
            "kd",
        ),
        "intent": ("keyword_data.search_intent_info.main_intent", "main_intent", "intent"),
        "url": ("ranked_serp_element.serp_item.url", "url", "page"),
        "domain": ("ranked_serp_element.serp_item.domain", "domain", "target"),
        "features": ("ranked_serp_element.serp_item_types", "serp_item_types", "serp_features"),
    },
    "ahrefs": {
        "keyword": ("Keyword", "keyword"),
        "position": ("Current position", "Position", "position"),
        "prev_position": ("Previous position", "previous_position"),
        "volume": ("Volume", "Search volume", "volume"),
        "difficulty": ("KD", "Difficulty", "kd"),
        "intent": ("Intent", "intent"),
        "url": ("Current URL", "URL", "url"),
        "domain": ("Target", "Domain", "domain"),
        "features": ("SERP features", "serp_features"),
    },
    "semrush": {
        "keyword": ("Keyword", "keyword"),
        "position": ("Position", "position"),
        "prev_position": ("Previous Position", "Previous position", "previous_position"),
        "volume": ("Search Volume", "Volume", "volume"),
        "difficulty": ("Keyword Difficulty", "KD", "difficulty"),
        "intent": ("Intent", "intent"),
        "url": ("URL", "url"),
        "domain": ("Domain", "Competitor", "domain"),
        "features": ("SERP Features", "serp_features"),
    },
}

BL_MAP = {
    "dataforseo": {
        "ref": ("domain_from", "referring_domain"),
        "target": ("domain_to", "target_domain"),
        "src_url": ("url_from",),
        "dst_url": ("url_to", "target_url"),
        "authority": ("domain_from_rank", "rank", "authority"),
        "dofollow": ("dofollow", "is_dofollow"),
        "nofollow": (),
        "lost": ("is_lost", "lost"),
    },
    "ahrefs": {
        "ref": ("Referring domain", "Domain", "domain_from"),
        "target": ("Target", "Target domain", "domain_to"),
        "src_url": ("Referring page URL", "URL from", "url_from"),
        "dst_url": ("Target URL", "url_to"),
        "authority": ("Domain rating", "DR", "authority"),
        "dofollow": ("Type", "Dofollow", "dofollow"),
        "nofollow": (),
        "lost": ("Lost", "Lost status", "is_lost"),
    },
    "semrush": {
        "ref": ("Domain", "Source domain", "Referring domain", "domain_from"),
        "target": ("Target", "Target domain", "domain_to"),
        "src_url": ("Source URL", "url_from"),
        "dst_url": ("Target URL", "url_to"),
        "authority": ("Authority Score", "AS", "authority"),
        "dofollow": ("dofollow",),
        "nofollow": ("Nofollow", "nofollow"),
        "lost": ("Lost", "Lost link", "is_lost"),
    },
}


def _text(value, limit=200):
    if value is None:
        return ""
    if type(value) is not str:
        raise ValueError("expected string")
    return " ".join(CTRL_RE.sub(" ", value).split())[:limit]


def _num(value, *, lo=0.0, hi=1e12, allow_none=True):
    if value is None:
        if allow_none:
            return None
        raise ValueError("missing number")
    if isinstance(value, bool) or type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("invalid number")
    if not (lo <= value <= hi):
        raise ValueError("number out of range")
    return float(value)


def _flag(value):
    if value is None or isinstance(value, bool):
        return value
    if type(value) is str:
        low = value.strip().casefold()
        if low in ("true", "yes", "1", "dofollow", "lost", "dropped"):
            return True
        if low in ("false", "no", "0", "nofollow", "ugc", "sponsored", "active", ""):
            return False
    return None


def _host(value):
    if type(value) is not str:
        return None
    raw = CTRL_RE.sub(" ", value).strip()
    if not raw or any(ch.isspace() for ch in raw):
        return None
    parsed = urlsplit(raw if "://" in raw else f"https://{raw}")
    if (
        parsed.scheme not in ("http", "https")
        or parsed.username
        or parsed.password
        or not parsed.hostname
    ):
        return None
    host = parsed.hostname.casefold().rstrip(".")
    host = host[4:] if host.startswith("www.") and host.count(".") >= 2 else host
    return host if HOST_RE.fullmatch(host) else None


def _safe_url(value):
    if type(value) is not str:
        return None
    raw = value.strip()
    if not raw or CTRL_RE.search(raw) or any(ch.isspace() for ch in raw):
        return None
    parsed = urlsplit(raw)
    if parsed.scheme.casefold() not in ("http", "https") or parsed.username or parsed.password:
        return None
    host = _host(parsed.hostname)
    if not host:
        return None
    return f"{parsed.scheme.casefold()}://{host}{parsed.path or '/'}"[:300]


def _pick(row, paths):
    for path in paths:
        cur = row
        for part in path.split("."):
            if not isinstance(cur, dict) or part not in cur:
                cur = None
                break
            cur = cur[part]
        if cur is not None:
            return cur
    return None


def _intent(row, spec):
    tokens = []
    raw = _pick(row, spec["intent"])
    if isinstance(raw, list):
        tokens = [str(item) for item in raw]
    elif type(raw) is str and raw.strip():
        tokens = re.split(r"[,;/|]+", raw)
    else:
        tokens = [
            k
            for k in ("Informational", "Commercial", "Transactional", "Navigational")
            if _flag(row.get(k)) is True
        ]
    found = sorted(
        {INTENT_MAP[t.strip().casefold()] for t in tokens if t.strip().casefold() in INTENT_MAP}
    )
    return "unknown" if not found else (found[0] if len(found) == 1 else "mixed")


def _features(value):
    items = (
        value if isinstance(value, list) else (re.split(r"[,;|]+", value) if type(value) is str else [])
    )
    return sorted({_text(str(x), 40).casefold() for x in items if _text(str(x), 40)})[:10]


def _budget(raw):
    if raw is None:
        return dict(DEFAULT_BUDGET)
    if not isinstance(raw, dict) or raw.keys() - DEFAULT_BUDGET.keys():
        raise ValueError("invalid budget")
    cfg = dict(DEFAULT_BUDGET)
    for k, v in raw.items():
        if k in ("max_rows", "max_findings", "max_age_days"):
            if isinstance(v, bool) or type(v) is not int or v < 0:
                raise ValueError("invalid budget integer")
            cap = (
                HARD_MAX_ROWS
                if k == "max_rows"
                else (HARD_MAX_FINDINGS if k == "max_findings" else 365)
            )
            cfg[k] = min(v, cap)
        else:
            cfg[k] = _num(v, allow_none=False)
    return cfg


def _provenance(exp, ref_date, max_age):
    if not isinstance(exp, dict) or exp.get("authorized") is not True:
        raise ValueError("export must be explicitly authorized")
    provider = exp.get("provider")
    source = _text(exp.get("source"), 120)
    locale = _text(exp.get("locale"), 32)
    device = exp.get("device")
    if (
        provider not in PROVIDERS
        or not source
        or not LOCALE_RE.fullmatch(locale)
        or device not in DEVICES
    ):
        raise ValueError("invalid export provenance")
    if type(exp.get("as_of")) is not str:
        raise ValueError("invalid as_of")
    as_of = date.fromisoformat(exp["as_of"])
    cost = _num(exp.get("cost_usd"), allow_none=True)
    credits = _num(exp.get("credits"), allow_none=True)
    age = (ref_date - as_of).days if ref_date else None
    return {
        "provider": provider,
        "source": source,
        "as_of": as_of.isoformat(),
        "locale": locale.casefold(),
        "device": device,
        "authorized": True,
        "cost_usd": cost,
        "credits": credits,
        "age_days": age,
        "stale": age is not None and age > max_age,
        "keywords": len(exp.get("keywords") or ()),
        "backlinks": len(exp.get("backlinks") or ()),
    }


def _score(kind, vol, diff, best_pos, comp_count, prev_pos, intent):
    vol_pts = min(35.0, math.log10(max(vol, 0.0) + 1.0) * 8.5)
    pos_pts = max(0.0, 20.0 - max((best_pos or 20.0) - 1.0, 0.0)) + min(5.0, comp_count * 1.5)
    ease = (25.0 - min(25.0, diff * 0.25)) if diff is not None else 12.0
    bonus = 10.0 if kind == "lost_keyword" and (prev_pos is not None and prev_pos <= 10) else 0.0
    return round(min(100.0, vol_pts + pos_pts + INTENT_SCORE.get(intent, 5) + ease + bonus), 1)


def competition(data):
    """Analyze authorized offline competitor exports with provenance and budget controls."""
    if not isinstance(data, dict) or type(data.get("own_domain")) is not str:
        raise ValueError("own_domain required")
    if any(ch in data["own_domain"] for ch in ":/?#"):
        raise ValueError("own_domain must be a hostname")
    own = _host(data["own_domain"])
    if not own:
        raise ValueError("invalid own_domain")
    ref_raw = data.get("as_of")
    if ref_raw is not None and type(ref_raw) is not str:
        raise ValueError("invalid as_of")
    ref_date = date.fromisoformat(ref_raw) if ref_raw else None
    cfg = _budget(data.get("budget"))
    comp_filter = None
    if data.get("competitors") is not None:
        if not isinstance(data["competitors"], list):
            raise ValueError("invalid competitors")
        comp_filter = {_host(c) for c in data["competitors"]}
        if None in comp_filter:
            raise ValueError("invalid competitor domain")
    exports = data.get("exports", [])
    if not isinstance(exports, list):
        raise ValueError("exports must be a list")

    provenance, total_rows, total_cost, total_credits = [], 0, 0.0, 0.0
    unreported_cost = False
    for exp in exports:
        if isinstance(exp, dict):
            for field in ("keywords", "backlinks"):
                if exp.get(field) is not None and not isinstance(exp[field], list):
                    raise ValueError(f"{field} must be a list")
        meta = _provenance(exp, ref_date, cfg["max_age_days"])
        total_rows += meta["keywords"] + meta["backlinks"]
        total_cost += meta["cost_usd"] or 0.0
        total_credits += meta["credits"] or 0.0
        unreported_cost |= meta["cost_usd"] is None and meta["credits"] is None
        provenance.append(meta)

    exceeded = [
        k
        for k, v, lim in (
            ("cost_usd", total_cost, cfg["max_cost_usd"]),
            ("credits", total_credits, cfg["max_credits"]),
            ("rows", total_rows, cfg["max_rows"]),
        )
        if v > lim
    ]
    budget_info = {
        "limits": cfg,
        "cost_usd": round(total_cost, 4),
        "credits": round(total_credits, 4),
        "rows": total_rows,
        "exceeded": exceeded,
        "cost_unreported": unreported_cost,
    }
    if not exports:
        return {
            "status": "no_exports",
            "own_domain": own,
            "provenance": [],
            "budget": budget_info,
            "warnings": [],
            "summary": {"total_candidates": 0, "returned_findings": 0, "truncated": False},
            "intent_summary": {},
            "serp_features": {},
            "backlink_overlap": {"overlap": 0, "gap": 0, "own_only": 0},
            "findings": [],
        }
    if exceeded:
        return {
            "status": "budget_exceeded",
            "own_domain": own,
            "provenance": provenance,
            "budget": budget_info,
            "warnings": ["budget_exceeded"],
            "summary": {"total_candidates": 0, "returned_findings": 0, "truncated": False},
            "intent_summary": {},
            "serp_features": {},
            "backlink_overlap": {"overlap": 0, "gap": 0, "own_only": 0},
            "findings": [],
        }

    kw_data, bl_data, skipped_rows, skipped_urls, dup_rows = {}, {}, 0, 0, 0
    for exp, meta in zip(exports, provenance):
        kspec, bspec = KW_MAP[meta["provider"]], BL_MAP[meta["provider"]]
        for row in exp.get("keywords") or ():
            if not isinstance(row, dict):
                skipped_rows += 1
                continue
            kw = _text(_pick(row, kspec["keyword"]), 160).casefold()
            raw_url = _pick(row, kspec["url"])
            url = _safe_url(raw_url) if raw_url is not None else None
            if raw_url is not None and url is None:
                skipped_urls += 1
            dom = _host(_pick(row, kspec["domain"]) or raw_url)
            if not kw or not dom or (dom != own and comp_filter is not None and dom not in comp_filter):
                skipped_rows += 1
                continue
            pos = _num(_pick(row, kspec["position"]), lo=1.0, hi=500.0)
            prev = _num(_pick(row, kspec["prev_position"]), lo=1.0, hi=500.0)
            vol = _num(_pick(row, kspec["volume"]), lo=0.0, hi=1e9)
            diff = _num(_pick(row, kspec["difficulty"]), lo=0.0, hi=100.0)
            intent = _intent(row, kspec)
            feats = _features(_pick(row, kspec["features"]))
            lost_flag = _flag(row.get("lost") if "lost" in row else row.get("is_lost")) is True
            entry = kw_data.setdefault(
                (kw, meta["provider"], meta["locale"], meta["device"]),
                {
                    "own": None,
                    "comps": {},
                    "volume": 0.0,
                    "difficulty": None,
                    "intent": "unknown",
                    "features": set(),
                    "sources": set(),
                },
            )
            # Pick a single observation, preferring recent, complete rows.
            rank = (meta["as_of"], int(vol is not None) + int(diff is not None),
                    meta["source"], dom, vol or 0, -(diff if diff is not None else 101), intent)
            if "rank" not in entry or rank > entry["rank"]:
                entry.update(rank=rank, volume_known=vol is not None, volume=vol or 0.0,
                             difficulty=diff, intent=intent)
            entry["features"].update(feats)
            entry["sources"].add(meta["source"])
            rec = (meta["as_of"], pos, prev, url, lost_flag)
            if dom == own:
                if entry["own"] is not None:
                    dup_rows += 1
                if entry["own"] is None or (rec[0], -(pos or 999)) > (
                    entry["own"][0],
                    -(entry["own"][1] or 999),
                ):
                    entry["own"] = rec
            else:
                old = entry["comps"].get(dom)
                if old is not None:
                    dup_rows += 1
                if old is None or (rec[0], -(pos or 999)) > (old[0], -(old[1] or 999)):
                    entry["comps"][dom] = rec
        for row in exp.get("backlinks") or ():
            if not isinstance(row, dict):
                skipped_rows += 1
                continue
            ref = _host(_pick(row, bspec["ref"]) or _pick(row, bspec["src_url"]))
            dst = _host(_pick(row, bspec["target"]) or _pick(row, bspec["dst_url"]))
            for raw_u in (_pick(row, bspec["src_url"]), _pick(row, bspec["dst_url"])):
                if raw_u is not None and _safe_url(raw_u) is None:
                    skipped_urls += 1
            if (
                not ref
                or not dst
                or ref == dst
                or ref == own
                or (dst != own and comp_filter is not None and dst not in comp_filter)
            ):
                skipped_rows += 1
                continue
            if _flag(_pick(row, bspec["lost"])) is True:
                continue
            auth = _num(_pick(row, bspec["authority"]), lo=0.0, hi=100.0)
            raw = _pick(row, bspec["nofollow"]) if bspec["nofollow"] else None
            nf = (True if isinstance(raw, str) and set(raw.lower().split()) & {"nofollow", "ugc", "sponsored"}
                  else _flag(raw) if raw != "" else None)
            df = (not nf) if nf is not None else _flag(_pick(row, bspec["dofollow"]))
            bl = bl_data.setdefault(
                ref,
                {"own": False, "comps": set(), "authority": 0.0, "dofollow": False, "sources": set()},
            )
            bl["own"] |= dst == own
            if dst != own:
                bl["comps"].add(dst)
            bl["authority"] = max(bl["authority"], auth or 0.0)
            bl["dofollow"] |= df is True
            bl["sources"].add(meta["source"])

    findings, intent_counts, feat_counts = [], {}, Counter()
    for (kw, provider, locale, device), e in kw_data.items():
        own_pos, prev_pos, lost_flag = (
            (e["own"][1], e["own"][2], e["own"][4]) if e["own"] else (None, None, False)
        )
        active_comps = sorted(
            (p, d) for d, (_, p, _, _, lg) in e["comps"].items() if not lg and p is not None and p <= 20
        )
        best_pos = active_comps[0][0] if active_comps else None
        comp_doms = sorted(d for _, d in active_comps)
        kind = action = None
        if e["own"] and (
            lost_flag
            or (
                prev_pos is not None
                and prev_pos <= 20
                and (
                    own_pos is None
                    or own_pos > 100
                    or own_pos - prev_pos >= 5
                    or (prev_pos <= 10 and own_pos > 10)
                )
            )
        ):
            kind = "lost_keyword"
            action = (
                f"Audit dropped URL for '{kw}' against content decay, internal links, and intent shift."
            )
        elif best_pos is not None and own_pos is None:
            kind = "content_gap"
            action = f"Create or expand a dedicated {e['intent']} page targeting '{kw}'."
        elif best_pos is not None and own_pos is not None and own_pos - best_pos >= 3:
            kind = "keyword_gap"
            action = f"Strengthen existing page for '{kw}' to close the {int(own_pos - best_pos)}-position gap."
        if not kind:
            continue
        score = _score(
            kind, e["volume"], e["difficulty"], best_pos, len(comp_doms), prev_pos, e["intent"]
        )
        bucket = intent_counts.setdefault(e["intent"], {"count": 0, "volume": 0})
        bucket["count"] += 1
        bucket["volume"] += int(e["volume"])
        feat_counts.update(e["features"])
        findings.append(
            {
                "kind": kind,
                "priority": score,
                "tier": "high" if score >= 70 else ("medium" if score >= 45 else "low"),
                "target": kw,
                "provider": provider,
                "locale": locale,
                "device": device,
                "metric_date": e["rank"][0],
                "metric_source": e["rank"][2],
                "intent": e["intent"],
                "own_position": own_pos,
                "previous_position": prev_pos,
                "best_competitor_position": best_pos,
                "competitors": comp_doms,
                "search_volume": int(e["volume"]) if e.get("volume_known") else None,
                "difficulty": e["difficulty"],
                "serp_features": sorted(e["features"]),
                "sources": sorted(e["sources"]),
                "action": action,
            }
        )

    overlap_cnt = gap_cnt = own_only_cnt = 0
    for ref, b in bl_data.items():
        if b["own"] and b["comps"]:
            overlap_cnt += 1
        elif b["own"]:
            own_only_cnt += 1
        elif b["comps"]:
            gap_cnt += 1
            score = round(
                min(
                    100.0,
                    20.0
                    + min(45.0, b["authority"] * 0.45)
                    + min(25.0, len(b["comps"]) * 10.0)
                    + (10.0 if b["dofollow"] else 0.0),
                ),
                1,
            )
            findings.append(
                {
                    "kind": "backlink_gap",
                    "priority": score,
                    "tier": "high" if score >= 70 else ("medium" if score >= 45 else "low"),
                    "target": ref,
                    "competitors": sorted(b["comps"]),
                    "authority": b["authority"],
                    "dofollow": b["dofollow"],
                    "sources": sorted(b["sources"]),
                    "action": f"Review '{ref}' relevance for outreach; links to {len(b['comps'])} competitor(s), not {own}.",
                }
            )

    findings.sort(key=lambda f: (-f["priority"], KIND_ORDER[f["kind"]], f["target"]))
    limit = cfg["max_findings"]
    bounded = findings[:limit]
    dates = [date.fromisoformat(m["as_of"]) for m in provenance]
    warnings = []
    if len({m["provider"] for m in provenance}) > 1:
        warnings.append("mixed_providers")
    if len({m["locale"] for m in provenance}) > 1:
        warnings.append("mixed_locale")
    if len({m["device"] for m in provenance}) > 1:
        warnings.append("mixed_device")
    if (max(dates) - min(dates)).days > 7:
        warnings.append("date_spread")
    if any(m["stale"] for m in provenance):
        warnings.append("stale_export")
    if unreported_cost:
        warnings.append("cost_unreported")
    if skipped_rows:
        warnings.append(f"skipped_rows:{skipped_rows}")
    if skipped_urls:
        warnings.append(f"skipped_urls:{skipped_urls}")
    if dup_rows:
        warnings.append(f"deduplicated_rows:{dup_rows}")
    counts = Counter(f["kind"] for f in findings)
    return {
        "status": "reported",
        "own_domain": own,
        "provenance": provenance,
        "budget": budget_info,
        "warnings": warnings,
        "summary": {
            "lost_keywords": counts["lost_keyword"],
            "content_gaps": counts["content_gap"],
            "keyword_gaps": counts["keyword_gap"],
            "backlink_gaps": counts["backlink_gap"],
            "total_candidates": len(findings),
            "returned_findings": len(bounded),
            "truncated": len(findings) > len(bounded),
        },
        "intent_summary": dict(sorted(intent_counts.items())),
        "serp_features": dict(feat_counts.most_common(10)),
        "backlink_overlap": {"overlap": overlap_cnt, "gap": gap_cnt, "own_only": own_only_cnt},
        "findings": bounded,
    }

def import_reports(data):
    from gsc_live import normalize_provider
    from datetime import datetime,timezone
    exports=list(data.get("exports",[]))
    reports=data["reports"]
    if not isinstance(reports,list) or not 1<=len(reports)<=100:
        raise ValueError("Expected 1-100 reports")
    for report in reports:
        response=report["response"]
        if report["authorized"] is not True or response["provider"]!="semrush":
            raise ValueError("Use authorized Semrush responses")
        normalize_provider(response)
        if (report.get("device") not in DEVICES or report.get("device") != response.get("device")):
            raise ValueError("Require matching provider device evidence")
        stamp=datetime.fromisoformat(response["fetched_at"]).astimezone(timezone.utc)
        target=_host(response["target"])
        if not target or not isinstance(response["result"],list) or len(response["result"])>1000:
            raise ValueError("Invalid rank report")
        keywords=[]
        for row in response["result"]:
            if _host(row["url"])!=target:
                raise ValueError("Unexpected target")
            keywords.append(dict(row,domain=target))
        exports.append(dict(provider="semrush",source="saved domain_organic "+target,
            authorized=True,locale=response["database"],device=report["device"],
            as_of=stamp.date().isoformat(),keywords=keywords,cost_usd=report.get("cost_usd")))
    if len({(e["as_of"],e["locale"],e["device"],e["provider"]) for e in exports})!=1:
        raise ValueError("Use matching observations")
    return dict(data,exports=exports)

def reconcile(data):
    """Match authorized snapshots without blending provider estimates."""
    from gsc_page import normalize_url

    exports = data["exports"]
    host = data["host"]
    if (not HOST_RE.fullmatch(host) or not 2 <= len(exports) <= 3
            or sum(len(e["rows"]) for e in exports) > HARD_MAX_ROWS):
        raise ValueError("Invalid export set")
    providers = set()
    scope = None
    pages = {}
    seen = set()
    for export in exports:
        provider = export["provider"]
        key = (date.fromisoformat(export["as_of"]).isoformat(), export["country"], export["device"])
        if (provider not in ("screamingfrog", "semrush", "ahrefs") or provider in providers
                or export["authorized"] is not True or not export["rows"]
                or not re.fullmatch("[a-z]{2}", key[1]) or key[2] not in ("desktop","mobile")
                or scope and key != scope):
            raise ValueError("Incompatible snapshots")
        scope = key
        providers.add(provider)
        for row in export["rows"]:
            crawl = provider == "screamingfrog"
            raw = row["Address"] if crawl else _pick(row, KW_MAP[provider]["url"])
            parts = urlsplit(raw)
            if (parts.netloc != host or parts.scheme not in ("http","https")
                    or parts.query or parts.fragment or not _safe_url(raw)):
                raise ValueError("Expected a clean URL on the exact host")
            url = normalize_url(raw)
            page = pages.setdefault(url, dict(url=url, crawl=None, rankings={}))
            if crawl:
                status = str(row["Status Code"])
                if page["crawl"] or not re.fullmatch("[1-5][0-9]{2}",status):
                    raise ValueError("Ambiguous crawl row")
                page["crawl"] = dict(status=int(status), indexability=_text(row["Indexability"]))
            else:
                keyword = _text(_pick(row, KW_MAP[provider]["keyword"])).casefold()
                rank = str(_pick(row, KW_MAP[provider]["position"]))
                identity = (url, keyword, provider)
                if not keyword or not re.fullmatch("[1-9][0-9]{0,4}",rank) or identity in seen:
                    raise ValueError("Ambiguous rank")
                seen.add(identity)
                page["rankings"].setdefault(keyword,{})[provider] = int(rank)
    if "screamingfrog" not in providers:
        raise ValueError("Missing crawl")
    for page in pages.values():
        crawl = page["crawl"]
        page["status"] = ("not_crawled" if not crawl else "no_rank_data" if not page["rankings"]
                          else "review" if crawl["status"] != 200 or crawl["indexability"].lower() != "indexable"
                          else "matched")
        page["disagreements"] = sorted(k for k,v in page["rankings"].items() if len(set(v.values())) > 1)
    return dict(host=host, as_of=scope[0], country=scope[1], device=scope[2],
                providers=sorted(providers), pages=[pages[u] for u in sorted(pages)], requests=0)

def provider_matrix(data):
    """Separate scoped time series, never turn a domain score into a keyword rank."""
    from datetime import datetime
    from gsc_live import normalize_provider, provider_check
    if data.get("authorized") is not True:
        raise ValueError("Authorized exports required")
    quality = provider_check(data)
    if quality["blocking"]:
        return dict(quality, series=[])
    series = {}
    for row in data["responses"]:
        obs = normalize_provider(row)
        scope = dict(obs["scope"])
        as_of = scope.pop("as_of")
        if as_of is not None:
            date.fromisoformat(as_of)
        for metric in obs["metrics"]:
            key = (obs["provider"], *scope.values(), metric["metric"], metric.get("keyword"), metric.get("url"))
            group = series.setdefault(key, dict(provider=obs["provider"], scope=scope,
                                                metric=metric["metric"], unit=metric["unit"], points=[]))
            group["points"].append(dict(metric, fetched_at=obs["fetched_at"], as_of=as_of))
    for group in series.values():
        points = group["points"]
        points.sort(key=lambda p: datetime.fromisoformat(p["fetched_at"]))
        times = [datetime.fromisoformat(p["fetched_at"]) for p in points]
        comparable = len(points)>1 and len(set(times))==len(points)
        if any(p["as_of"] for p in points):
            days = [p["as_of"] for p in points]
            comparable = comparable and all(days) and days == sorted(set(days))
        group["latest_delta"] = points[-1]["value"]-points[-2]["value"] if comparable else None
    return dict(quality, series=list(series.values()))

def market_history(data):
    """Use complete, single-market snapshots. Missing observations are never zero ranks."""
    from collections import defaultdict
    from gsc_page import normalize_url
    exports = data["exports"]
    reference = date.fromisoformat(data["as_of"])
    limits = _budget(data.get("budget"))
    if not isinstance(exports, list) or not 1 <= len(exports) <= 1000:
        raise ValueError("Expected up to 1000 authorized exports")
    groups = defaultdict(list)
    cost = credits = count = 0
    missing_cost = False
    markets = set()
    for batch in exports:
        meta = _provenance(batch, reference, limits["max_age_days"])
        if date.fromisoformat(meta["as_of"]) > reference:
            raise ValueError("Future observation")
        markets.add((meta["provider"], meta["locale"], meta["device"]))
        groups[meta["as_of"]].append(batch)
        cost += meta["cost_usd"] or 0
        missing_cost |= meta["cost_usd"] is None
        credits += meta["credits"] or 0
        count += meta["keywords"] + meta["backlinks"]
    if (len(markets) != 1 or count > limits["max_rows"] or cost > limits["max_cost_usd"]
            or credits > limits["max_credits"] or len(groups)>366):
        raise ValueError("Separate markets or reduce the aggregate budget")
    provider, locale, device = markets.pop()
    geography = {tuple(str(b.get(k,"")).strip().casefold() for k in ("country","city")) for b in exports}
    if len(geography)!=1:
        raise ValueError("Separate geography panels")
    country, city = geography.pop()
    if (country and not re.fullmatch("[a-z]{2}",country)) or (city and (not country or len(city)>96)):
        raise ValueError("Use two-letter country and optional city")
    spec = KW_MAP[provider]
    if data.get("competitors") is not None:
        if not isinstance(data["competitors"], list):
            raise ValueError("Expected competitor list")
        rivals = {_host(host) for host in data["competitors"]}
        if None in rivals:
            raise ValueError("Invalid competitor")
        data = dict(data, competitors=sorted(rivals))
    timeline = []
    tracks = defaultdict(dict)
    previous = None
    last_keys = last_refs = last_urls = None
    for day, batches in sorted(groups.items()):
        keys, refs, lost, lost_links = set(), set(), set(), set()
        ranked_urls = defaultdict(dict)
        observed_urls = set()
        report = competition(dict(data, exports=batches))
        if report["status"] != "reported":
            raise ValueError("Incomplete competition snapshot")
        for batch in batches:
            link_spec = BL_MAP[provider]
            for link in batch.get("backlinks",[]):
                if not isinstance(link,dict):
                    continue
                ref = _host(_pick(link,link_spec["ref"]) or _pick(link,link_spec["src_url"]))
                dst = _host(_pick(link,link_spec["target"]) or _pick(link,link_spec["dst_url"]))
                if not ref or not dst or ref==dst:
                    continue
                if dst!=report["own_domain"] and data.get("competitors") is not None and dst not in data["competitors"]:
                    continue
                if _flag(_pick(link,link_spec["lost"])) is True:
                    lost_links.add((dst,ref))
                else:
                    refs.add((dst,ref))
            for row in batch.get("keywords", []):
                if not isinstance(row, dict):
                    raise ValueError("Invalid keyword observation")
                keyword = _text(_pick(row, spec["keyword"]), 160).casefold()
                url = _pick(row, spec["url"])
                host = _host(_pick(row, spec["domain"]) or url)
                if not host or not keyword or (url and (_host(url) != host or not _safe_url(url))):
                    raise ValueError("Invalid ranked URL or domain")
                if host != report["own_domain"] and data.get("competitors") is not None and host not in data["competitors"]:
                    continue
                if _flag(row.get("lost",row.get("is_lost"))) is True:
                    lost.add((host,keyword))
                    continue
                rank = _num(_pick(row,spec["position"]),lo=1,hi=500)
                if rank is None:
                    continue
                if not rank.is_integer():
                    raise ValueError("Expected an integer rank")
                keys.add((host,keyword))
                series = tracks[keyword,host]
                url = normalize_url(url) if url else None
                if url:
                    seen_urls = ranked_urls[host,keyword]
                    seen_urls[url] = min(int(rank), seen_urls.get(url,501))
                    observed_urls.add((host,url))
                old = series.get(day)
                if not old or (rank, not url, url or "") < (old["rank"], not old["url"], old["url"] or ""):
                    series[day] = dict(rank=int(rank), url=url, source=batch["source"],
                                       features=sorted(_features(_pick(row,spec["features"]))),
                                       intent=_intent(row,spec),
                                       volume=_num(_pick(row,spec["volume"]),lo=0,hi=1e9),
                                       difficulty=_num(_pick(row,spec["difficulty"]),lo=0,hi=100))
        summary = report["summary"]
        changes = {k:summary[k]-previous[k] for k in ("keyword_gaps","content_gaps","backlink_gaps")} if previous else None
        cap = limits["max_findings"]
        def movements(current, prior, losses):
            result = {"reported_losses":losses, "also_present":losses & current}
            if prior is not None:
                result.update(first_seen_since_previous=current-prior, absent_since_previous=prior-current)
            return {k:dict(count=len(v),sample=sorted(v)[:cap]) for k,v in result.items()}
        domains = defaultdict(set)
        for host,keyword in keys:
            domains[host].add(keyword)
        own_terms = domains.pop(report["own_domain"],set())
        competitors = sorted((dict(host=h, shared=len(terms & own_terms), unique=len(terms-own_terms),
                            gaps=sorted(terms-own_terms)[:cap]) for h,terms in domains.items()),
                            key=lambda item:(-item["shared"],-item["unique"],item["host"]))
        distributions = defaultdict(Counter)
        for host, keyword in keys:
            point = tracks[keyword,host][day]
            rank = point["rank"]
            distributions[host].update(observed=1, top3=int(rank<=3), top10=int(rank<=10))
        conflicts = [dict(host=h, keyword=k, urls=sorted(items.items(), key=lambda x:(x[1],x[0]))[:10])
                     for (h,k), items in sorted(ranked_urls.items()) if len(items)>1]
        page_movement = movements(observed_urls,last_urls,set())
        last_urls = observed_urls
        timeline.append(dict(date=day, summary=summary, change=changes, budget=report["budget"],
                             rank_bands=dict(sorted(distributions.items())),
                             competing_urls=conflicts[:cap], competing_url_count=len(conflicts),
                             ranked_pages=page_movement,
                             keyword_movement=movements(keys,last_keys,lost),
                             referring_domains=movements(refs,last_refs,lost_links),
                             rivals=competitors[:cap],
                             sources=report["provenance"], warnings=report["warnings"], findings=report["findings"]))
        last_keys,last_refs = keys,refs
        previous = summary
    dates = sorted(groups)
    interval = (date.fromisoformat(dates[-1])-date.fromisoformat(dates[-2])).days if len(dates)>1 else None
    series = []
    for (keyword, host), points in sorted(tracks.items()):
        last = points.get(dates[-1])
        prior = points.get(dates[-2]) if len(dates)>1 else None
        delta = prior["rank"]-last["rank"] if prior and last else None
        series.append(dict(keyword=keyword, host=host, points=points, change=delta, interval_days=interval,
                           missing=len(dates)-len(points), url_changed=(
                               prior["url"] != last["url"] if last and prior and last["url"] and prior["url"] else None)))
    opportunities = []
    if data.get("competitors"):
        for (keyword,host), points in tracks.items():
            if host != report["own_domain"] or dates[-1] not in points:
                continue
            rivals = [(tracks.get((keyword,rival),{}).get(dates[-1],{}).get("rank",501),rival)
                      for rival in data["competitors"]]
            best, rival = min(rivals)
            point = points[dates[-1]]
            if best < point["rank"]:
                opportunities.append(dict(keyword=keyword, url=point["url"], competitor=rival,
                                          gap=point["rank"]-best, rank=point["rank"],
                                          as_of=dates[-1], volume=point["volume"],
                                          difficulty=point["difficulty"],source=point["source"]))
    opportunities.sort(key=lambda item:(item["rank"],item["keyword"]))
    stale = dates[-1] != data["as_of"]
    for row in series:
        row["observed_change"] = row["change"]
        row["observed_url_changed"] = row["url_changed"]
        if stale or interval != 1:
            row["change"] = row["url_changed"] = None
    return dict(opportunities=[] if stale else opportunities[:limits["max_findings"]],
                country=country or None, city=city or None, stale=stale,last_observed=dates[-1],
                provider=provider, locale=locale, device=device, timeline=timeline, series=series,
                rows=count, known_cost_usd=round(cost,4), cost_incomplete=missing_cost, credits=credits, requests=0)

def market_batches(data, folder, through):
    from gsc_release import strict_json
    end = date.fromisoformat(through)
    if folder.is_symlink() or not folder.is_dir() or end < date.fromisoformat(data["as_of"]):
        raise ValueError("Use a private directory and a date on or after the baseline")
    files = sorted(folder.glob("*.json"))
    if (len(files)>366 or any(f.is_symlink() or not f.is_file() for f in files)
            or sum(f.stat().st_size for f in files)>100_000_000):
        raise ValueError("Use a bounded directory of regular exports")
    batches = data["exports"] + [strict_json(f.read_bytes()) for f in files]
    if len({(b["as_of"],b["source"]) for b in batches}) != len(batches):
        raise ValueError("Duplicate daily source")
    return dict(data, as_of=through, exports=batches)


def market_inbox(data, folder, through):
    end = date.fromisoformat(through)
    result = market_history(market_batches(data,folder,through))
    days = {row["date"] for row in result["timeline"]}
    start = date.fromisoformat(min(days))
    if (end-start).days >= 366:
        raise ValueError("Use a rolling year")
    missing = [date.fromordinal(n).isoformat() for n in range(start.toordinal(),end.toordinal()+1)
               if date.fromordinal(n).isoformat() not in days]
    result.update(last_observed=max(days), stale=through not in days)
    if result["stale"]:
        result["opportunities"] = []
    return dict(result, missing_days=missing, through=through, blocking=int(bool(missing)))

def market_portfolio(data):
    """Keep currency, provider and rank evidence separate per market."""
    panels = data["markets"]
    if not isinstance(panels, list) or not 1 <= len(panels) <= 32:
        raise ValueError("Supply 1 to 32 market panels")
    seen = set()
    rows = []
    for panel in panels:
        if _host(panel["own_domain"]) != _host(data["own_domain"]) or panel["as_of"] != data["as_of"]:
            raise ValueError("Use one property and reporting date")
        result = market_history(panel)
        key = tuple(result[k].casefold() for k in ("provider", "locale", "device"))
        key += (result["country"],result["city"])
        if key in seen:
            raise ValueError("Duplicate market")
        seen.add(key)
        rows.append(
            {
                k: result[k]
                for k in (
                    "provider",
                    "locale",
                    "device",
                    "opportunities", "country", "city",
                    "last_observed",
                    "stale",
                    "known_cost_usd",
                    "cost_incomplete",
                    "credits",
                )
            }
        )
    return dict(markets=rows, requests=0, blocking=int(any(r["stale"] for r in rows)))
