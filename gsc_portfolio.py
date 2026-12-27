"""Offline single-tenant portfolio aggregation, policy checks, and budget gates."""

from datetime import date
from decimal import Decimal
import hashlib, json, math, re
from typing import Literal, TypedDict
from urllib.parse import urlsplit

SCHEMA = "serpweft.portfolio.v1"
PROVIDERS = ("ahrefs", "semrush", "dataforseo")
MODES = ("export", "mcp_handoff")
ALERT_CODES = ("insufficient_history", "traffic_drop", "blocking_regression")
INCOMPLETE_KEYS = ("status_observed", "render_observed")
_SLUG, _HEX, _SHA = (
    re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$"),
    re.compile(r"^[0-9a-f]{7,64}$"),
    re.compile(r"^[0-9a-f]{64}$"),
)
_CUR, _CODE, _SRC = (
    re.compile(r"^[A-Z]{3}$"),
    re.compile(r"^[a-z0-9_]{1,100}$"),
    re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,79}$"),
)
_HOST = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
_SECRET_KEY = re.compile(
    r"(?:api[_-]?key|secret|passw(?:or)?d|token|authorization|cookie|credential|private[_-]?key|bearer|access[_-]?key|oauth|session[_-]?id)",
    re.I,
)
_SECRET_VAL = re.compile(
    r"(?:bearer\s+\S+|basic\s+\S+|-----begin\s|aiza[0-9a-z_-]{10,}|sk-[0-9a-z_-]{10,}|ghp_[0-9a-z]{10,}|github_pat_[0-9a-z_]{10,}|xox[baprs]-[0-9a-z-]+|akia[0-9a-z]{16}|[?&](?:api[_-]?key|token|key|secret)=|password\s*=)",
    re.I,
)
_REQ_PROV = {"provider", "mode", "site", "client", "cost", "currency", "provenance"}
_REP_KEYS = {"id", "site", "client", "through", "commit", "alerts", "review", "provenance", "providers"}
_POL_KEYS = {
    "max_blocking",
    "allow_traffic_drop",
    "require_review_commit",
    "require_digest",
    "allowed_providers",
    "max_staleness_days",
    "min_revisions",
}


class GateResult(TypedDict):
    code: str
    status: Literal["pass", "warn", "fail"]
    detail: str


class RevisionRow(TypedDict):
    id: str | None
    through: str
    commit: str | None
    clicks: int | None
    baseline: int | float | None
    alerts: list[str]
    blocking: int | None
    providers_cost: float


class PortfolioReport(TypedDict):
    schema: str
    site: str
    client: str
    status: Literal["pass", "warn", "fail"]
    passed: bool
    policy: dict[str, object]
    trend: dict[str, object]
    budget: dict[str, object]
    gates: list[GateResult]
    policy_violations: list[str]
    provenance: dict[str, object]


def _keys(obj: object, req: set[str], allowed: set[str]) -> dict[str, object]:
    if not isinstance(obj, dict) or not req <= obj.keys() or obj.keys() - allowed:
        raise ValueError("invalid object keys")
    return obj


def _iso(val: object) -> str:
    if not isinstance(val, str) or date.fromisoformat(val).isoformat() != val:
        raise ValueError("invalid ISO date")
    return val


def _uint(val: object) -> int:
    if type(val) is not int or val < 0:
        raise ValueError("expected nonnegative int")
    return val


def _dec(val: object) -> Decimal:
    if type(val) not in (int, float) or not math.isfinite(val) or val < 0:
        raise ValueError("expected nonnegative finite number")
    return Decimal(0) if val == 0 else Decimal(str(val))


def _str_list(val: object, allowed: tuple[str, ...], non_empty: bool = False) -> list[str]:
    if not isinstance(val, list) or (non_empty and not val):
        raise ValueError("invalid list")
    if any(not isinstance(x, str) or x not in allowed for x in val) or len(val) != len(set(val)):
        raise ValueError("invalid list items")
    return list(val)


def _site(val: object) -> str:
    if (
        not isinstance(val, str)
        or not 1 <= len(val) <= 253
        or not val.isprintable()
        or any(c in val for c in " \t*?#@")
    ):
        raise ValueError("invalid site")
    if val.startswith("sc-domain:"):
        if not _HOST.fullmatch(val[10:]):
            raise ValueError("invalid domain property")
        return val
    u = urlsplit(val)
    if (
        u.scheme not in ("https", "http")
        or not u.hostname
        or u.username is not None
        or u.password is not None
    ):
        raise ValueError("invalid url property")
    return val


def _no_secrets(obj: object, depth: int = 0) -> None:
    if depth > 12:
        raise ValueError("nesting too deep")
    if isinstance(obj, dict):
        for k, v in obj.items():
            if not isinstance(k, str) or _SECRET_KEY.search(k):
                raise ValueError("forbidden key")
            _no_secrets(v, depth + 1)
    elif isinstance(obj, list):
        for item in obj:
            _no_secrets(item, depth + 1)
    elif isinstance(obj, str) and (not obj.isprintable() or _SECRET_VAL.search(obj)):
        raise ValueError("forbidden value")


def _prov(raw: object) -> dict[str, object]:
    p = _keys(raw, {"source", "exported_at"}, {"source", "exported_at", "sha256"})
    if not isinstance(p["source"], str) or not _SRC.fullmatch(p["source"]) or "://" in p["source"]:
        raise ValueError("invalid provenance source")
    out: dict[str, object] = {"source": p["source"], "exported_at": _iso(p["exported_at"])}
    if "sha256" in p:
        if not isinstance(p["sha256"], str) or not _SHA.fullmatch(p["sha256"]):
            raise ValueError("invalid provenance sha256")
        out["sha256"] = p["sha256"]
    return out


def _alerts(raw: object, through: str) -> dict[str, object]:
    keys = {"through", "alerts", "baseline", "clicks"}
    a = _keys(raw, keys, keys)
    if _iso(a["through"]) != through:
        raise ValueError("alerts date mismatch")
    return {
        "alerts": _str_list(a["alerts"], ALERT_CODES),
        "baseline": None if a["baseline"] is None else float(_dec(a["baseline"])),
        "clicks": None if a["clicks"] is None else _uint(a["clicks"]),
    }


def _review(raw: object, rep_commit: str | None) -> dict[str, object]:
    r = _keys(
        raw,
        {"blocking"},
        {"blocking", "commit", "profile", "review_sha256", "page_codes", "incomplete"},
    )
    commit = r.get("commit")
    if commit is not None and (
        not isinstance(commit, str)
        or not _HEX.fullmatch(commit)
        or (rep_commit and commit != rep_commit)
    ):
        raise ValueError("invalid or mismatched review commit")
    if "profile" in r and r["profile"] not in ("strict", "balanced"):
        raise ValueError("invalid review profile")
    if "review_sha256" in r and (
        not isinstance(r["review_sha256"], str) or not _SHA.fullmatch(r["review_sha256"])
    ):
        raise ValueError("invalid review digest")
    if "page_codes" in r and (
        not isinstance(r["page_codes"], list)
        or len(r["page_codes"]) > 100
        or any(not isinstance(c, str) or not _CODE.fullmatch(c) for c in r["page_codes"])
    ):
        raise ValueError("invalid page_codes")
    if "incomplete" in r:
        _str_list(r["incomplete"], INCOMPLETE_KEYS)
    return {"blocking": _uint(r["blocking"]), "commit": commit or rep_commit}


def _policy(raw: object) -> dict[str, object]:
    p = _keys({} if raw is None else raw, set(), _POL_KEYS)
    flags = (
        p.get("allow_traffic_drop", False),
        p.get("require_review_commit", False),
        p.get("require_digest", False),
    )
    min_rev, stale = _uint(p.get("min_revisions", 1)), p.get("max_staleness_days")
    if any(type(x) is not bool for x in flags) or min_rev < 1:
        raise ValueError("invalid policy")
    return {
        "max_blocking": _uint(p.get("max_blocking", 0)),
        "allow_traffic_drop": flags[0],
        "require_review_commit": flags[1],
        "require_digest": flags[2],
        "allowed_providers": _str_list(
            p.get("allowed_providers", list(PROVIDERS)), PROVIDERS, non_empty=True
        ),
        "max_staleness_days": None if stale is None else _uint(stale),
        "min_revisions": min_rev,
    }


def portfolio(data: object) -> PortfolioReport:
    """Validate and aggregate single-tenant offline reports, trends, policy, and budget."""
    _no_secrets(data)
    top = _keys(
        data,
        {"site", "client", "reports", "budget"},
        {"schema", "site", "client", "reports", "budget", "policy", "as_of"},
    )
    if top.get("schema", SCHEMA) != SCHEMA:
        raise ValueError("unsupported schema")
    site, client = _site(top["site"]), top["client"]
    if not isinstance(client, str) or not _SLUG.fullmatch(client):
        raise ValueError("invalid client")
    b_in = _keys(top["budget"], {"limit"}, {"limit", "currency"})
    currency = b_in.get("currency", "USD")
    if not isinstance(currency, str) or not _CUR.fullmatch(currency):
        raise ValueError("invalid currency")
    limit, pol = _dec(b_in["limit"]), _policy(top.get("policy"))
    as_of = None if "as_of" not in top else _iso(top["as_of"])
    raw_reports = top["reports"]
    if not isinstance(raw_reports, list) or not 1 <= len(raw_reports) <= 500:
        raise ValueError("invalid reports")
    revisions: list[RevisionRow] = []
    seen_ids, modes, sources = set(), set(), set()
    spend, counts = {p: Decimal(0) for p in PROVIDERS}, {p: 0 for p in PROVIDERS}
    digests_ok = digests_all = 0
    missing_rv_commit = mismatch = False
    canon: list[dict[str, object]] = []
    for entry in raw_reports:
        rep = _keys(entry, {"site", "client", "through", "provenance"}, _REP_KEYS)
        if rep["site"] != site or rep["client"] != client:
            raise ValueError("tenant mismatch")
        through, rid, commit = _iso(rep["through"]), rep.get("id"), rep.get("commit")
        if rid is not None:
            if not isinstance(rid, str) or not _SLUG.fullmatch(rid) or rid in seen_ids:
                raise ValueError("invalid or duplicate report id")
            seen_ids.add(rid)
        if commit is not None and (not isinstance(commit, str) or not _HEX.fullmatch(commit)):
            raise ValueError("invalid commit")
        prov = _prov(rep["provenance"])
        sources.add(str(prov["source"]))
        digests_all += 1
        digests_ok += int("sha256" in prov)
        al = _alerts(rep["alerts"], through) if "alerts" in rep else None
        rv = _review(rep["review"], commit) if "review" in rep else None
        provs = rep.get("providers", [])
        if not isinstance(provs, list) or len(provs) > 50 or (al is None and rv is None and not provs):
            raise ValueError("invalid or empty report")
        missing_rv_commit = missing_rv_commit or (rv is not None and rv["commit"] is None)
        mismatch = mismatch or (
            al is not None
            and rv is not None
            and ("blocking_regression" in al["alerts"]) != (rv["blocking"] > 0)
        )
        rep_cost, p_names = Decimal(0), []
        for item in provs:
            pr = _keys(item, _REQ_PROV, _REQ_PROV)
            if pr["site"] != site or pr["client"] != client:
                raise ValueError("provider tenant mismatch")
            name, mode = pr["provider"], pr["mode"]
            if name not in PROVIDERS or mode not in MODES or pr["currency"] != currency:
                raise ValueError("invalid provider entry")
            cost, pp = _dec(pr["cost"]), _prov(pr["provenance"])
            sources.add(str(pp["source"]))
            digests_all += 1
            digests_ok += int("sha256" in pp)
            spend[name] += cost
            counts[name] += 1
            rep_cost += cost
            modes.add(mode)
            p_names.append(f"{name}:{mode}:{cost}")
        row: RevisionRow = {
            "id": rid,
            "through": through,
            "commit": rv["commit"] if rv else commit,
            "clicks": al["clicks"] if al else None,
            "baseline": al["baseline"] if al else None,
            "alerts": al["alerts"] if al else [],
            "blocking": rv["blocking"] if rv else None,
            "providers_cost": round(float(rep_cost), 6),
        }
        revisions.append(row)
        canon.append({"row": row, "prov": prov, "providers": sorted(p_names)})
    revisions.sort(key=lambda r: (r["through"], r["id"] or "", r["commit"] or ""))
    canon.sort(key=lambda c: (c["row"]["through"], c["row"]["id"] or "", c["row"]["commit"] or ""))
    c_pts = [r["clicks"] for r in revisions if r["clicks"] is not None]
    b_pts = [r["blocking"] for r in revisions if r["blocking"] is not None]
    net_d = (c_pts[-1] - c_pts[0]) if len(c_pts) >= 2 else None
    direction = (
        "insufficient_history"
        if net_d is None
        else "up"
        if net_d > 0
        else "down"
        if net_d < 0
        else "flat"
    )
    latest, total = revisions[-1], sum(spend.values(), Decimal(0))
    latest_blk, max_blk = (b_pts[-1] if b_pts else None), int(pol["max_blocking"])
    gates: list[GateResult] = []

    def gate(code: str, ok: bool, detail: str, warn: bool = False) -> None:
        gates.append(
            {"code": code, "status": "pass" if ok else ("warn" if warn else "fail"), "detail": detail}
        )

    gate(
        "blocking_regressions",
        latest_blk is None or latest_blk <= max_blk,
        f"blocking={latest_blk}, max={max_blk}",
    )
    gate(
        "traffic_alerts",
        bool(pol["allow_traffic_drop"]) or "traffic_drop" not in latest["alerts"],
        f"alerts={latest['alerts']}",
    )
    gate(
        "history_coverage",
        len(revisions) >= int(pol["min_revisions"]),
        f"revisions={len(revisions)}, min={pol['min_revisions']}",
    )
    gate(
        "budget",
        total <= limit,
        f"total={round(float(total), 6)}, limit={round(float(limit), 6)} {currency}",
    )
    disallowed = sorted(p for p in PROVIDERS if counts[p] and p not in pol["allowed_providers"])
    gate("provider_policy", not disallowed, f"disallowed={disallowed}")
    gate(
        "review_commit",
        not (pol["require_review_commit"] and missing_rv_commit),
        "missing review commit" if missing_rv_commit else "ok",
    )
    gate(
        "provenance_digests",
        digests_ok == digests_all,
        f"{digests_ok}/{digests_all} digested",
        warn=not bool(pol["require_digest"]),
    )
    if mismatch:
        gate(
            "alert_review_mismatch",
            False,
            "blocking_regression alert disagrees with review blocking count",
            warn=True,
        )
    if as_of is not None and pol["max_staleness_days"] is not None:
        age = (date.fromisoformat(as_of) - date.fromisoformat(latest["through"])).days
        gate(
            "freshness",
            0 <= age <= int(pol["max_staleness_days"]),
            f"age_days={age}, max={pol['max_staleness_days']}",
        )
    violations = [g["code"] for g in gates if g["status"] == "fail"]
    status: Literal["pass", "warn", "fail"] = (
        "fail" if violations else ("warn" if any(g["status"] == "warn" for g in gates) else "pass")
    )
    raw_canon = json.dumps(
        {"site": site, "client": client, "items": canon},
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()
    return {
        "schema": SCHEMA,
        "site": site,
        "client": client,
        "status": status,
        "passed": status != "fail",
        "policy": pol,
        "trend": {
            "direction": direction,
            "revisions_count": len(revisions),
            "click_points": len(c_pts),
            "latest_through": latest["through"],
            "first_clicks": c_pts[0] if c_pts else None,
            "latest_clicks": c_pts[-1] if c_pts else None,
            "net_click_delta": net_d,
            "recent_click_delta": (c_pts[-1] - c_pts[-2]) if len(c_pts) >= 2 else None,
            "latest_blocking": latest_blk,
            "blocking_delta": (b_pts[-1] - b_pts[-2]) if len(b_pts) >= 2 else None,
            "latest_alerts": latest["alerts"],
            "revisions": revisions,
        },
        "budget": {
            "currency": currency,
            "limit": round(float(limit), 6),
            "total_cost": round(float(total), 6),
            "remaining": round(float(limit - total), 6),
            "utilization": None if limit == 0 else round(float(total / limit), 6),
            "within_budget": total <= limit,
            "by_provider": {p: round(float(spend[p]), 6) for p in PROVIDERS},
            "handoff_counts": counts,
            "modes": sorted(modes),
        },
        "gates": gates,
        "policy_violations": violations,
        "provenance": {
            "mode": "offline_in_memory",
            "network_fetched": False,
            "sources": sorted(sources),
            "digests_present": digests_ok,
            "digests_total": digests_all,
            "verified_chain": digests_ok == digests_all,
            "digest_sha256": hashlib.sha256(raw_canon).hexdigest(),
            "note": "Caller-supplied offline attestations only; no remote fetch or external signature verification.",
        },
    }


def sites(data):
    """Expose summaries for a single client without mixing properties or currencies."""
    groups = data["properties"]
    if not isinstance(groups, list) or not 1 <= len(groups) <= 50:
        raise ValueError
    summary = {}
    for group in groups:
        if group["client"] != data["client"] or group["site"] in summary:
            raise ValueError
        result = portfolio(group)
        summary[result["site"]] = dict(
            status=result["status"],
            budget=result["budget"],
            alerts=result["trend"]["latest_alerts"],
            through=result["trend"]["latest_through"],
            violations=result["policy_violations"],
            blocking=result["trend"]["latest_blocking"],
        )
    return dict(
        client=data["client"],
        sites=summary,
        passed=all(s["status"] != "fail" for s in summary.values()),
    )
