"""Deterministic, descriptive heuristics over matched final web search rows."""

from math import erfc, sqrt
from collections import defaultdict
from heapq import nsmallest


def query_pages(rows):
    groups = defaultdict(dict)
    for row in rows:
        query, page = row["keys"]
        if row["impressions"] > 0:
            groups[query][page] = row
    return groups


def overlaps(previous, current, limit):
    old = query_pages(previous)
    new = query_pages(current)
    found = []

    def leaders(group):
        return nsmallest(
            2,
            group,
            key=lambda url: (-group[url]["clicks"], -group[url]["impressions"], url),
        )

    for query, group in new.items():
        if len(group) < 2:
            continue
        pages = leaders(group)
        a, b = (group[url] for url in pages)
        if min(a["impressions"], b["impressions"]) < 20:
            continue
        prior = old.get(query, {})
        leader = leaders(prior)[0] if prior else None
        switched = None
        if all(p in prior for p in pages) and leader in pages:
            switched = (
                leader != pages[0]
                if a["clicks"] != b["clicks"]
                and prior[pages[0]]["clicks"] != prior[pages[1]]["clicks"]
                else None
            )
        found.append(
            {
                "query": query,
                "pages": pages,
                "previous_leader": leader,
                "leader_changed": switched,
                "clicks": [a["clicks"], b["clicks"]],
                "impressions": [a["impressions"], b["impressions"]],
                "page_count": len(group),
            }
        )
    return nsmallest(
        limit,
        found,
        key=lambda x: (
            x["leader_changed"] is not True,
            -min(x["impressions"]),
            x["query"],
        ),
    )


def quick_wins(rows, limit):
    # Benchmark against other results in this property's observed position band.
    bands = defaultdict(list)
    for row in rows:
        position = row.get("position")
        if position and 3 <= position <= 20 and row["impressions"] >= 100:
            bands[next(k for k in (5, 10, 15, 20) if position <= k)].append(row)
    found = []
    for band, group in bands.items():
        if len(group) < 4:
            continue

        # Sort once per band, then exclude each candidate by rank in constant time.
        def peers(metric):
            values = sorted((metric(r), i) for i, r in enumerate(group))
            n = len(values) - 1
            result = [0.0] * len(group)
            for rank, (_, i) in enumerate(values):
                result[i] = (
                    sum(values[k + (rank <= k)][0] for k in ((n - 1) // 2, n // 2)) / 2
                )
            return result

        rates = peers(lambda r: r["clicks"] / r["impressions"])
        positions = peers(lambda r: r["position"])
        for r, other_ctr, position in zip(group, rates, positions, strict=True):
            gap = other_ctr * r["impressions"] - r["clicks"]
            if gap >= 1 and abs(r["position"] - position) <= 1.5:
                query, page = r["keys"]
                found.append(
                    {
                        "page": page,
                        "query": query,
                        "impressions": r["impressions"],
                        "position": round(r["position"], 2),
                        "ctr": round(r["clicks"] / r["impressions"], 5),
                        "peer_ctr": round(other_ctr, 5),
                        "peer_count": len(group) - 1,
                        "peer_median_position": round(position, 2),
                        "band_end": band,
                        "illustrative_gap_clicks": round(gap, 1),
                    }
                )
    return nsmallest(
        limit,
        found,
        key=lambda x: (-x["illustrative_gap_clicks"], x["page"], x["query"]),
    )


def near_first_page(rows, limit):
    """Queries just past the first page. Needs no peers, so small sites get a starting point."""
    found = [
        {
            "page": row["keys"][1],
            "query": row["keys"][0],
            "impressions": row["impressions"],
            "clicks": row["clicks"],
            "position": round(row["position"], 2),
            "confidence": "medium" if row["impressions"] >= 100 else "low",
        }
        for row in rows
        if 10 < (row.get("position") or 0) <= 20 and row["impressions"] >= 10
    ]
    return nsmallest(
        limit, found, key=lambda x: (-x["impressions"], x["page"], x["query"])
    )


def decay(windows, limit):
    maps = [{r["keys"][0]: r for r in rows} for rows in windows]
    found = []
    for page in set.intersection(*(set(w) for w in maps)):
        rows = [m[page] for m in maps]
        a, b, c = [r["clicks"] for r in rows]
        if a > b > c and a >= 20 and c <= a * 0.8:
            found.append(
                {
                    "page": page,
                    "clicks": [a, b, c],
                    "lost_clicks": a - c,
                    "change_pct": round(100 * (c / a - 1), 1),
                    "impressions": [r["impressions"] for r in rows],
                    "positions": [r.get("position") for r in rows],
                }
            )
    return nsmallest(limit, found, key=lambda x: (-x["lost_clicks"], x["page"]))


def links(rows, target, excluded, limit):
    scores = defaultdict(list)
    for query, group in query_pages(rows).items():
        if target not in group:
            continue
        for url, row in group.items():
            if url == target or url in excluded:
                continue
            scores[url].append(
                (min(group[target]["impressions"], row["impressions"]), query)
            )
    found = []
    for url, pairs in scores.items():
        if len(pairs) < 2:
            continue
        found.append(
            {
                "source": url,
                "target": target,
                "shared_query_count": len(pairs),
                "sample_queries": [q for _, q in sorted(pairs, reverse=True)[:3]],
                "overlap_weight": sum(w for w, _ in pairs),
            }
        )
    return nsmallest(
        limit,
        found,
        key=lambda x: (-x["shared_query_count"], -x["overlap_weight"], x["source"]),
    )


def backlog(pages, queries, limit, capped, pillars=()):
    """One task per page. Keep observed losses separate from unconfirmed and modeled changes."""
    previous, current = ({r["keys"][0]: r for r in period} for period in pages[-2:])
    tasks = {}

    def add(url, kind, priority, weight, check, metrics):
        task = tasks.setdefault(
            url,
            {
                "page": url,
                "priority": priority,
                "weight": weight,
                "signals": [],
                "verify": [
                    "Map the exact route to source",
                    "Check intent, render and compare sibling routes",
                    "Record actual deployment date",
                ],
            },
        )
        if (priority, -weight) < (task["priority"], -task["weight"]):
            task.update(priority=priority, weight=weight)
        task["signals"].append({"kind": kind, "check": check, "evidence": metrics})

    if not capped:
        for url in nsmallest(
            limit,
            previous.keys() - current.keys(),
            key=lambda u: (-previous[u]["clicks"], u),
        ):
            if previous[url]["clicks"] > 0:
                add(
                    url,
                    "missing",
                    2,
                    previous[url]["clicks"],
                    "Confirm by exact filter and inspect redirects and indexing.",
                    {
                        "previous_clicks": previous[url]["clicks"],
                        "current_clicks": None,
                    },
                )
    for url in previous.keys() & current.keys():
        a, b = previous[url], current[url]
        lost = a["clicks"] - b["clicks"]
        if lost > 0:
            add(
                url,
                "click_loss",
                1,
                lost,
                "Run plan_page_fix and verify query intent.",
                {"lost_clicks": lost},
            )
    for item in decay(pages, limit):
        add(
            item["page"],
            "decay",
            2,
            item["lost_clicks"],
            "Review content age and seasonality.",
            item,
        )

    # Rank pages before applying the task limit. A query-heavy page must not occupy every slot.
    def distinct(items, key):
        seen = set()
        for item in items:
            url = key(item)
            if url not in seen:
                yield item
                seen.add(url)
                if len(seen) >= limit:
                    break

    count = len(queries[-1])
    for item in distinct(overlaps(*queries, count), lambda x: x["pages"][0]):
        if item["leader_changed"]:
            add(
                item["pages"][0],
                "overlap",
                3,
                min(item["impressions"]),
                "Compare intents and canonical targets on both pages.",
                item,
            )
    for item in distinct(quick_wins(queries[-1], count), lambda x: x["page"]):
        add(
            item["page"],
            "ctr_gap",
            4,
            item["illustrative_gap_clicks"],
            "Review snippet and device mix before changing titles.",
            item,
        )
    for item in distinct(near_first_page(queries[-1], count), lambda x: x["page"]):
        add(
            item["page"],
            "near_first_page",
            5,
            item["impressions"],
            "Check that the page answers this query well, then review internal links.",
            item,
        )
    selected = nsmallest(
        limit, tasks.values(), key=lambda t: (t["priority"], -t["weight"], t["page"] not in pillars, t["page"])
    )
    for t in selected:
        t.pop("weight")
        t["action"] = (
            "investigate"
            if any(s["kind"] == "missing" for s in t["signals"])
            else "verify_source"
        )
    return selected


def device_shift(before, after):
    groups = [
        {r["keys"][0]: r for r in w.get("devices", []) if r.get("impressions")}
        for w in (before, after)
    ]
    a, b = groups
    totals = [sum(r["impressions"] for r in g.values()) for g in groups]
    if (
        not a
        or a.keys() != b.keys()
        or any(
            n != (w.get("totals") or {}).get("impressions")
            for n, w in zip(totals, (before, after))
        )
    ):
        return {"device_mix_incomplete": True}
    mix = within = 0
    for key in a:
        x, y = a[key], b[key]
        p, q = x["impressions"] / totals[0], y["impressions"] / totals[1]
        r, s = x["clicks"] / x["impressions"], y["clicks"] / y["impressions"]
        mix += 50 * (q - p) * (r + s)
        within += 50 * (s - r) * (p + q)
    return {"device_mix_pp": round(mix, 4), "within_device_ctr_pp": round(within, 4)}


def uncertainty(a, b):
    if not all(
        r and r.get("impressions") and 0 <= r["clicks"] <= r["impressions"]
        for r in (a, b)
    ):
        return None
    x, y = a["impressions"], b["impressions"]
    pooled = (a["clicks"] + b["clicks"]) / (x + y)
    se = sqrt(pooled * (1 - pooled) * (1 / x + 1 / y))
    z = (b["clicks"] / y - a["clicks"] / x) / se if se else 0
    return {
        "ctr_z_score": round(z, 4),
        "ctr_p_value": round(erfc(abs(z) / sqrt(2)), 6),
        "low_sample": min(a["clicks"], b["clicks"], x - a["clicks"], y - b["clicks"])
        < 15,
        "weak_signal": abs(z) < 1.96,
        "assumption": "Independent impressions approximation. Descriptive only.",
    }
