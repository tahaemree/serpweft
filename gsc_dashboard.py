"""Offline HTML. No external resources or active content from reports."""

from html import escape
from urllib.parse import urlsplit
from gsc_workspace import workspace
from gsc_page import page_in_property


def text(value):
    return escape(str(value)) if value is not None else "—"


def table(labels, rows):
    head = "".join("<th>" + text(label) + "</th>" for label in labels)
    body = "".join(
        "<tr>" + "".join("<td>" + text(item) + "</td>" for item in row) + "</tr>"
        for row in rows
    )
    if not body:
        return "<p>No observations supplied.</p>"
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def dashboard(data):
    source = data["workspace"]
    plan = workspace(source)
    site = plan["site_url"]
    for key in (
        "trend",
        "keywords",
        "competition",
        "visibility",
        "graph",
        "operations",
    ):
        if key in data and (
            data[key]["client"] != plan["client"] or data[key]["site_url"] != site
        ):
            raise ValueError("Report scope mismatch")

    def rows(key):
        return data.get(key, {}).get("rows", [])

    if "operations" in data and data["operations"].get("commit") != plan["commit"]:
        raise ValueError("Operations revision mismatch")
    tasks = plan["tasks"]
    trend = rows("trend")
    if any(type(row.get("clicks")) != int or row["clicks"] < 0 for row in trend):
        raise ValueError("Invalid trend")
    high = max([r["clicks"] for r in trend] + [1])
    chart = "".join(
        f'<div class="col"><b>{r["clicks"]}</b><i style="height:{100 * r["clicks"] / high:.2f}px"></i><small>{text(r["date"])}</small></div>'
        for r in trend[-14:]
    )
    delta = ""
    if len(trend) >= 2:
        diff = trend[-1]["clicks"] - trend[-2]["clicks"]
        delta = f'<small class="delta">{diff:+,} vs previous observation</small>'
    if not chart:
        chart = "<p>No traffic series supplied.</p>"
    route_rows = []
    for item in tasks:
        route_rows.append(
            (
                item["priority"].upper(),
                urlsplit(item["page"]).path,
                item["source"],
                item["traffic_clicks"],
                (item["business"] or {}).get("key_events"),
                ", ".join(item["error_codes"] + item["warning_codes"])
                or item["action"],
            )
        )
    graph = data.get("graph", {}).get("edges", {})
    edges = []
    for url, entry in graph.items():
        if not page_in_property(site, url):
            raise ValueError("Graph scope mismatch")
        for target in entry["targets"]:
            if not page_in_property(site, target):
                raise ValueError("Graph scope mismatch")
            edges.append(
                (
                    urlsplit(url).path,
                    "→",
                    urlsplit(target).path,
                    "broken"
                    if target not in graph
                    else "nofollow"
                    if target in entry.get("nofollow", [])
                    else "follow",
                )
            )
    sections = {
        "Pages": table(
            ["Priority", "Page", "Source", "Clicks", "Key events", "Review"], route_rows
        ),
        "Changes": table(
            ["Source", "Line", "Finding", "Before", "After", "Level"],
            [
                (
                    r.get("source") or r.get("file"),
                    r.get("line"),
                    r["code"],
                    r.get("before"),
                    r.get("after"),
                    r["level"],
                )
                for r in source["review"]["regressions"]
            ],
        )
        + "<h3>Proposed edits</h3>"
        + table(
            ["Source", "Change", "Risk", "Routes", "Verification"],
            [
                (r["source"], r["kind"], r["risk"], r["affected_count"], r["verify"][0])
                for r in plan["simulation"]
            ],
        ),
        "Operations": table(
            [
                "Observed",
                "Service",
                "Status",
                "Requests",
                "Reserved (¢)",
                "Reported (USD)",
            ],
            [
                (
                    r["date"],
                    r["service"],
                    r["status"],
                    r.get("requests"),
                    r.get("reserved_cents"),
                    r.get("reported_cost_usd"),
                )
                for r in rows("operations")
            ],
        )
        + "<p>Reservations are estimates. A dash indicates missing data.</p>",
        "Evidence": table(
            ["Blocker", "Scope", "Details"],
            [(r["code"], r["scope"], r["detail"]) for r in plan["blockers"]],
        )
        + table(["Missing evidence"], [(v,) for v in plan["evidence_gaps"]])
        + table(
            ["Unmapped file", "Level", "Finding"],
            [(r["file"], r["level"], r["code"]) for r in plan["unmapped"]],
        ),
        "Links": table(["From", "", "To", "State"], edges[:500]),
        "Search": table(
            ["Query", "Previous rank", "Current rank", "Competitor"],
            [
                (r["query"], r.get("previous"), r.get("current"), r.get("competitor"))
                for r in rows("keywords")
            ],
        )
        + table(
            ["Domain", "Gaps", "Lost keywords"],
            [
                (
                    r["own_domain"],
                    r["summary"]["keyword_gaps"],
                    r["summary"]["lost_keywords"],
                )
                for r in rows("competition")
            ],
        ),
        "AI visibility": table(
            ["Date", "AI clicks", "Overall clicks"],
            [
                (r["date"], r.get("ai_clicks"), r.get("clicks"))
                for r in rows("visibility")
            ],
        ),
        "Releases": table(
            ["Date", "Deployment", "Kind", "Direction", "Click change"],
            [
                (
                    r.get("deployed_on"),
                    r["id"],
                    r.get("kind"),
                    r.get("outcome", {}).get("status"),
                    r.get("outcome", {}).get("click_delta"),
                )
                for r in (source.get("experiments") or {}).get("records", [])
            ],
        )
        + "<h3>Rollback</h3>"
        + "".join("<p>" + text(s) + "</p>" for s in plan["rollback"]["steps"]),
    }
    tabs = "".join(
        f'<button aria-pressed="{str(i == 0).lower()}">{name}</button>'
        for i, name in enumerate(sections)
    )
    panes = "".join(
        "<section" + (" hidden" if i else "") + ">" + value + "</section>"
        for i, value in enumerate(sections.values())
    )
    return (
        STYLE
        + f"""
<header><b>SerpWeft</b><span>Local review</span><code>{text(plan["client"])}</code></header>
<main><div class="heading"><div><h1>{text(site.removeprefix("sc-domain:"))}</h1><p>Build <code>{text(plan["commit"][:12])}</code> · {text(plan["total_candidates"])} candidate pages</p></div><button id="print">Print report</button></div>
<div class="overview"><div class="decision"><strong>{len(plan["blockers"])} blockers</strong>
<p>{text(plan["risk"]).capitalize()} risk</p>
<div>{text(plan["blockers"][0]["detail"] if plan["blockers"] else "Confirm the evidence before deployment.")}</div></div>
<div class="plot"><h2>Organic clicks {delta}</h2><div class="chart">{chart}</div></div></div>
<nav>{tabs}</nav><div class="filter"><input type="search" placeholder="Filter visible rows" aria-label="Filter visible rows"><output></output></div>
{panes}
<footer>Local snapshot · {len(tasks)} of {plan["total_candidates"]} tasks · {min(len(edges), 500)} of {len(edges)} links · No automatic publishing</footer></main>
"""
        + SCRIPT
    )


STYLE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-REPORT_HASH'; base-uri 'none'; form-action 'none'">
<title>SerpWeft | Release review</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f5f6f2;color:#142f33;font:16px/1.5 system-ui,sans-serif}
header,.heading,nav,.filter{display:flex;align-items:center;gap:18px;flex-wrap:wrap}
header{background:#082c30;color:white;padding:17px 6vw}header b{letter-spacing:-1px;font-size:23px;color:#84f8be}
header code,.heading button,output{margin-left:auto}main{max-width:1440px;width:88%;margin:38px auto}
h1{font-size:clamp(32px,4vw,54px);letter-spacing:-.045em;line-height:1.1;margin:0;overflow-wrap:anywhere}
p{margin:8px 0;color:#546665}button,input{font:inherit;border:1px solid #bbc9c4;background:white;color:inherit;padding:9px 15px;border-radius:6px;max-width:100%}
button{cursor:pointer;font-weight:600}button:hover{background:#d6f2de}
.overview{display:grid;grid-template-columns:1fr 2fr;margin:28px 0;background:white;border:1px solid #dce3dc;border-radius:12px;overflow:hidden}
.decision,.plot{padding:26px;min-width:0}.decision{background:#123d3e;color:white}
strong{color:#ffd581;font-size:35px;letter-spacing:-1px}.decision p{color:#b6ead8}
h2{margin:0;font-size:17px}.chart{display:flex;align-items:flex-end;gap:12px;overflow:auto;min-height:150px}
.col{flex:1;text-align:center;min-width:52px}.col i{display:block;background:#25987e;margin:5px auto;border-radius:4px 4px 0 0;width:68%}
small{color:#526763}nav{gap:2px;border-bottom:1px solid #b9cac2}nav button{border:0;border-bottom:3px solid transparent;background:none;border-radius:0}
button[aria-pressed=true]{border-color:#00745e;color:#00614b}.filter{margin:20px 0;color:#536863}
.scroll{overflow:auto}table{width:100%;border-collapse:collapse;background:white;font-size:14px;margin-bottom:14px}
td,th{text-align:left;padding:15px;border-bottom:1px solid #dae2dc;white-space:nowrap}th{background:#e1ebe5}tr:hover{background:#fff8dd}
td:first-child{font-weight:650}footer{font-size:13px;color:#526763;padding:16px 0}
.delta{display:inline-block;letter-spacing:0;font:500 13px system-ui;margin-left:8px}
.chart{background:repeating-linear-gradient(0deg,transparent,transparent 39px,#edf3f0 39px,#edf3f0 40px)}
.col:last-child i{background:#0d4545}.col:last-child b{color:#0d4545}
td,.col{font-variant-numeric:tabular-nums}button:focus-visible,input:focus-visible{outline:3px solid #a76100;outline-offset:2px}
@media(max-width:720px){.overview{grid-template-columns:1fr}.heading button{margin-left:0}main{margin:24px auto}nav button{font-size:14px;padding:9px}.plot,.decision{padding:17px}}
@media print{nav,.filter,button{display:none}section[hidden],tr[hidden]{display:revert}.scroll{overflow:visible}td,th{white-space:normal;overflow-wrap:anywhere}}
</style>"""
SCRIPT = """<script>
const tabs=[...document.querySelectorAll("nav button")],panes=[...document.querySelectorAll("section")],q=document.querySelector("input")
function filter(){
 let count=0
 for(const row of document.querySelectorAll("section:not([hidden]) tbody tr")){
   row.hidden=!row.textContent.toLowerCase().includes(q.value.trim().toLowerCase())
   if(!row.hidden) count++
 }
 document.querySelector("output").textContent=count+" rows"
}
tabs.forEach((button,i)=>button.onclick=()=>{
 tabs.forEach((b,j)=>{b.setAttribute("aria-pressed",String(i===j));panes[j].hidden=i!==j})
 q.value="";filter()
})
q.oninput=filter;filter()
document.querySelector("#print").onclick=()=>window.print()
</script></html>"""

import base64
import hashlib
_inline=SCRIPT.split("<script>")[1].split("</script>")[0]
STYLE=STYLE.replace("REPORT_HASH",base64.b64encode(hashlib.sha256(_inline.encode()).digest()).decode())
