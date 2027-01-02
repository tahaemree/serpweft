"""Offline HTML. No external resources or active content from reports."""

import base64
import hashlib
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
    if "projects" in data:
        return portfolio_dashboard(data["projects"])
    source = data["workspace"]
    plan = workspace(source)
    site = plan["site_url"]
    for key in (
        "trend",
        "keywords",
        "competition",
        "visibility",
        "graph",
        "analysis",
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
            ["Source", "Build line", "Finding", "Before", "After", "Level"],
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
        "Lessons": table(
            ["Source", "Measured", "Excluded", "Windows", "Commits", "Positive windows", "Median click change", "Review"],
            [
                (
                    s["source"],
                    s["lessons"]["measured"],
                    s["lessons"]["excluded"],
                    s["lessons"]["windows"],
                    s["lessons"]["distinct_commits"],
                    s["lessons"]["positive_windows"],
                    s["lessons"]["median_click_delta"],
                    s["lessons"]["recommendation"],
                )
                for s in plan["simulation"]
            ],
        )
        + table(
            ["File", "Content signal"],
            [
                (item["file"], item["code"])
                for item in source["review"].get("content_advice", [])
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
        "Links": table(["From", "", "To", "State"], edges),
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
    if "analysis" in data:
        from gsc_ops import run_competition,run_geo,run_outcomes
        evidence=data["analysis"]
        if evidence.get("commit")!=plan["commit"] or set(evidence)-{"client","site_url","commit","geo","competition","outcomes","geo_history","content_map","reconcile"}:
            raise ValueError("Invalid analysis scope")
        domain=site.removeprefix("sc-domain:") if site.startswith("sc-domain:") else urlsplit(site).hostname
        if "content_map" in evidence:
            from gsc_verify import content_map
            if evidence["content_map"]["host"] != domain:
                raise ValueError("Different content property")
            content = content_map(evidence["content_map"])
            sections["Search"] += "<h3>Content coverage</h3>" + table(
                ["Page","Missing terms","Protected names missing","Link candidate"],
                [(r["url"],", ".join(r["missing"]),", ".join(r["missing_names"]),r["link_candidate"])
                 for r in content["pages"]])
        if "reconcile" in evidence:
            from gsc_competition import reconcile
            if evidence["reconcile"]["host"] != domain:
                raise ValueError("Different crawl property")
            crawl = reconcile(evidence["reconcile"])
            sections["Search"] += "<h3>Ranking and crawl conflicts</h3>" + table(
                ["Page","State","Position disagreements"],
                [(r["url"],r["status"],", ".join(r["disagreements"])) for r in crawl["pages"]])
        if "geo_history" in evidence:
            from gsc_visibility import geo_history
            if evidence["geo_history"]["domain"] != domain:
                raise ValueError("Different visibility property")
            history = geo_history(evidence["geo_history"])
            sections["AI visibility"] += "<h3>Citation changes</h3>" + table(
                ["Date","Service","Model","Locale","Device","Pairs","Gained","Lost"],
                [(w["current"],p["source"],p["model"],p["locale"],p["device"],p["matched"],
                  len(p["gained_pages"]),len(p["lost_pages"]))
                 for w in history["windows"] for p in w["panels"]])
        if "geo" in evidence:
            result=run_geo(evidence["geo"])
            if result["domain"]!=domain:
                raise ValueError("Different brand property")
            sections["AI visibility"]+="<h3>Matched prompt observations</h3>"+table(
                ["Service","Model","Locale","Device","Pairs","Missing","Cited","Mentions","Change (pp)"],
                [(p["source"],p["model"],p["locale"],p["device"],p["matched"],p["unmatched"],
                  p["current"]["cited"],p["current"]["mentions"],p["citation_delta_pp"]) for p in result["panels"]])
        if "competition" in evidence:
            if evidence["competition"]["own_domain"]!=domain:
                raise ValueError("Different competition property")
            result=run_competition(evidence["competition"])
            sections["Search"]+="<h3>Authorized opportunities</h3>"+table(
                ["Signal","Query or domain","Volume","Priority"],[(r.get("kind"),r.get("target"),r.get("search_volume"),r.get("priority")) for r in result["findings"][:100]])
        if "outcomes" in evidence:
            study=evidence["outcomes"]
            if study["site_url"]!=site or study["commit"]!=plan["commit"]:
                raise ValueError("Different experiment scope")
            result=run_outcomes(study)
            sections["Releases"]+="<h3>Secondary outcomes · "+text(result["currency"])+"</h3>"+table(
                ["Metric","Pairs","Units","Mean difference","95% interval","Review"],[(k,v["pairs"],v["units"],v["mean_difference"],v["bootstrap95"],v["status"]) for k,v in result["metrics"].items()])
    complete = sum(bool(t["devices"] and t["devices"]["complete"]) for t in tasks)
    coverage = (f'<label>Device evidence · {complete}/{len(tasks)} tasks '
                f'<progress value="{complete}" max="{len(tasks)}"></progress></label>'
                if tasks else "No repair tasks")
    sections["Priorities"] = (
        "<h3>Where to start</h3><p>Counts reflect observed traffic and events. Missing inputs are marked with a dash. "
        "Review the full group on both devices and measure again after 7, 14 and 28 days.</p>"
        + table(["Action", "Source", "Scope", "Routes", "Verified", "Clicks", "Key events", "Confidence"],
                [(r["action"], r["source"], r["effort"], r["routes"], r["verified"], r["clicks"],
                  r["key_events"], r["confidence"]) for r in plan["priorities"]]))
    sections["Repairs"] = (
        "<h3>Review before editing</h3><p>Next step · " + text(plan["agent_decision"]["next_step"])
        + "</p>" + table(["Page","Source","Source line","Build lines","Shared pages","Device proof","Check"],
            [(urlsplit(t["page"]).path,t["source"],t["source_line"],", ".join(map(str,t["build_lines"])) or None,
              t["sibling_count"],"missing" if not t["devices"] or not t["devices"]["complete"]
              else "compare" if t["devices"]["fields"] else "observed"," · ".join(t["checks"])) for t in tasks])
        + "<h3>Evidence gaps</h3>" + table(["Review"],[(g,) for g in plan["evidence_gaps"]]))
    sections["Evidence"] = (
        "<h3>What needs verification?</h3>"
        + table(["Evidence", "Status"], [(k, "present" if v else "missing")
            for k, v in plan["evidence_status"].items()])
        + "<h3>Review blockers</h3>" + table(["Code", "Reason"],
            [(b["code"], b["detail"]) for b in plan["blockers"]])
        + "<h3>Rollback</h3>" + table(["Steps"], [(s,) for s in plan["rollback"]["steps"]])
    )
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
<p>{text(plan["risk"]).capitalize()} risk · {text(plan["agent_decision"]["effective"])}</p>
<div>{text(plan["blockers"][0]["detail"] if plan["blockers"] else "Confirm the evidence before deployment.")}</div></div>
<div class="plot"><h2>Organic clicks {delta}</h2><div class="chart">{chart}</div></div></div>
<p>{coverage} · {len(plan["evidence_gaps"])} evidence gaps</p>
<nav>{tabs}</nav><div class="filter"><input type="search" placeholder="Filter visible rows" aria-label="Filter visible rows"><output></output></div>
{panes}
<footer>Local snapshot · {len(tasks)} of {plan["total_candidates"]} tasks · {len(edges)} links · No automatic publishing</footer></main>
"""
        + SCRIPT
    )


def portfolio_dashboard(projects):
    if not isinstance(projects, list) or not 1 <= len(projects) <= 100:
        raise ValueError("Use 1 to 100 projects")
    identities = set()
    reports = []
    for data in projects:
        if "projects" in data:
            raise ValueError("No nested portfolios")
        plan = workspace(data["workspace"])
        key = (plan["client"], plan["site_url"])
        if key in identities:
            raise ValueError("Duplicate project")
        identities.add(key)
        reports.append((plan, data))
    reports.sort(
        key=lambda p: (-len(p[0]["blockers"]), p[0]["client"], p[0]["site_url"])
    )
    options = ['<option value="all">All projects</option>']
    sections = []
    for i, (plan, data) in enumerate(reports):
        title = text(plan["client"]) + " · " + text(plan["site_url"])
        options.append(f'<option value="{i}">{title}</option>')
        sections.append(
            f'<article data-risk="{text(plan["risk"])}"><h2>{title}</h2>'
            + table(
                [
                    "Revision",
                    "Risk",
                    "Blockers",
                    "Candidates",
                    "Evidence gaps",
                    "Decision",
                ],
                [
                    (
                        plan["commit"][:12],
                        plan["risk"],
                        len(plan["blockers"]),
                        plan["total_candidates"],
                        len(plan["evidence_gaps"]),
                        plan["publish"]["effective"],
                    )
                ],
            )
            + "<details><summary>Review tasks and sources</summary>"
            + table(
                ["Priority", "Source", "Page", "Action", "Checks"],
                [
                    (
                        t["priority"],
                        t["source"],
                        t["page"],
                        t["action"],
                        " · ".join(t["checks"]),
                    )
                    for t in plan["tasks"]
                ],
            )
            + table(
                ["Blocker", "Detail"],
                [(b["code"], b["detail"]) for b in plan["blockers"]],
            )
            + "</details></article>"
        )
    blocked = sum(bool(plan["blockers"]) for plan, _ in reports)
    return (
        STYLE
        + f"""<header><b>SerpWeft</b><span>Private portfolio</span></header><main>
    <div class="heading"><h1>Project review</h1><button id="print">Print report</button></div>
    <p>{len(projects)} projects · {blocked} with blockers · No automatic publishing</p>
    <div class="filter"><label>Project <select id="project">{"".join(options)}</select></label>
    <label>Risk <select id="risk"><option value="all">All levels</option><option>high</option><option>unknown</option><option>limited</option></select></label>
    <output aria-live="polite"></output></div>{"".join(sections)}</main>"""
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
article{border-top:2px solid #315f5a;padding:18px 0 32px}article h2{overflow-wrap:anywhere}
summary{cursor:pointer;font-weight:650;color:#0b6358;padding-bottom:14px}
select{padding:9px;background:white;border:1px solid #a5bdb4;border-radius:5px;color:inherit;font:inherit;max-width:100%}
.filter label{min-width:0}th button{font:inherit;border:0;background:none;padding:0}th button:after{content:" ↕"}
th[aria-sort=ascending] button:after{content:" ↑"}th[aria-sort=descending] button:after{content:" ↓"}
:focus-visible{outline:3px solid #be7218;outline-offset:3px}
@media(max-width:720px){.overview{grid-template-columns:1fr}.heading button{margin-left:0}main{margin:24px auto}nav button{font-size:14px;padding:9px}.plot,.decision{padding:17px}}
@media print{nav,.filter,button{display:none}th button{display:inline}section[hidden],tr[hidden]{display:revert}.scroll{overflow:visible}td,th{white-space:normal;overflow-wrap:anywhere}}
</style>"""
SCRIPT = """<script>
const tabs=[...document.querySelectorAll("nav button")],panes=[...document.querySelectorAll("section")],q=document.querySelector("input")
const paging=document.querySelector("#pageswitch")
let offset=0,level="",depth=""
function filter(){
 if(paging){
   const rows=[...document.querySelectorAll("section:not([hidden]) tbody tr")]
   let hits=0
   const term=q.value.trim().toLowerCase()
   for(const row of rows){
     const ok=(!level||row.cells[1].textContent===level)&&(!depth||row.cells[1].textContent===depth)&&row.textContent.toLowerCase().includes(term)
     row.hidden=!ok||hits<offset||hits>=offset+50
     if(ok)hits++
   }
   document.querySelector("output").textContent=(level?level+" · ":"")+hits+" rows"
   paging.querySelector("span").textContent=hits?(offset+1)+"–"+Math.min(offset+50,hits)+" / "+hits:"No matches"
   document.querySelector("#prev").disabled=offset===0
   document.querySelector("#more").disabled=offset+50>=hits
   return
 }
 let count=0
 for(const row of document.querySelectorAll("section:not([hidden]) tbody tr")){
   row.hidden=!row.textContent.toLowerCase().includes(q.value.trim().toLowerCase())
   if(!row.hidden) count++
 }
 document.querySelector("output").textContent=count+" rows"
}
tabs.forEach((button,i)=>button.onclick=()=>{
 tabs.forEach((b,j)=>{b.setAttribute("aria-pressed",String(i===j));panes[j].hidden=i!==j})
 offset=0;level="";depth="";q.value="";filter()
})
if(q){q.oninput=()=>{offset=0;filter()};filter()}
if(paging){
 document.querySelector("#prev").onclick=()=>{offset=Math.max(0,offset-50);filter()}
 document.querySelector("#more").onclick=()=>{offset+=50;filter()}
 document.querySelector("#reset").onclick=()=>{level="";depth="";offset=0;q.value="";filter()}
 for(const b of document.querySelectorAll("[data-depth]"))b.onclick=()=>{
   depth=b.dataset.depth;offset=0;q.value="";filter()
   document.querySelector("output").textContent+=" at "+b.getAttribute("aria-label")
 }
 for(const b of document.querySelectorAll("[data-level]"))b.onclick=()=>{
   tabs[0].click();level=b.dataset.level;filter();q.focus()
 }
}
const picker=document.querySelector("#project"),risk=document.querySelector("#risk")
function projects(){
 let visible=0
 document.querySelectorAll("article").forEach((node,i)=>{
   node.hidden=(picker.value!=="all"&&picker.value!==String(i))||(risk.value!=="all"&&risk.value!==node.dataset.risk)
   if(!node.hidden) visible++
 })
 document.querySelector("output").textContent=visible+" projects"
}
if(picker){picker.onchange=risk.onchange=projects;projects()}
for(const table of document.querySelectorAll("table")){
 const headers=[...table.querySelectorAll("th")]
 headers.forEach((head,index)=>{
   const button=document.createElement("button")
   button.textContent=head.textContent
   head.replaceChildren(button)
   button.onclick=()=>{
     const ascending=head.getAttribute("aria-sort")!=="ascending"
     headers.forEach(h=>h.removeAttribute("aria-sort"))
     head.setAttribute("aria-sort",ascending?"ascending":"descending")
     const body=table.tBodies[0]
     const key=row=>row.cells[index].textContent
     const cmp=(a,b)=>Number.isFinite(Number(a))&&Number.isFinite(Number(b))?Number(a)-Number(b):a.localeCompare(b,undefined,{numeric:true})
     const sorted=[...body.rows].sort((a,b)=>(ascending?1:-1)*cmp(key(a),key(b)))
     const fragment=document.createDocumentFragment()
     for(const row of sorted)fragment.append(row)
     body.append(fragment)
     if(paging){offset=0;filter()}
   }
 })
}
document.querySelector("#print").onclick=()=>window.print()
</script></html>"""

_inline = SCRIPT.split("<script>")[1].split("</script>")[0]
STYLE = STYLE.replace(
    "REPORT_HASH", base64.b64encode(hashlib.sha256(_inline.encode()).digest()).decode()
)

def brief(data):
    """An allowlisted aggregate view, independent of private dashboard markup."""
    plan = workspace(data["workspace"])
    groups = plan["priorities"]
    decision = "Review blockers first" if plan["blockers"] else "Ready for human review"
    rows = [(i, "Resolve errors" if r["blocking"] else "Review opportunity", r["routes"],
             r["verified"], r["clicks"], r["key_events"], r["confidence"])
            for i, r in enumerate(groups, 1)]
    return (STYLE + "<header><b>SerpWeft</b> · Search performance</header><main>"
            + '<div class="heading"><h1>Decision brief</h1><button id="print">Print report</button></div>'
            + '<div class="overview"><div class="decision"><small>Next step</small><h2>' + decision
            + '</h2></div><div class="plot"><small>Coverage</small><h2>'
            + str(plan["total_candidates"]) + " candidate pages</h2>"
            + str(len(plan["evidence_gaps"])) + " evidence gaps</div></div>"
            + "<h2>Priority groups</h2>" + table(["Rank","Action","Routes","Verified","Clicks","Key events","Evidence"], rows)
            + "<p>Clicks and key events reflect available observations. A dash means unavailable. "
              "Partial evidence can understate exposure.</p><h2>Measurement plan</h2>"
              "<p>Confirm intent and verify affected pages on mobile and desktop before approval. "
              "Check comparable final search data on days 7, 14 and 28. "
              "Traffic gains remain unproven until measured.</p></main>" + SCRIPT)

AUDIT_STYLE = """<style>
body{background:#f2f7f6;color:#092f35;font-family:"Segoe UI",system-ui,sans-serif;font-variant-numeric:tabular-nums}
header{background:#092f35;padding-block:12px}header b{color:white}header span{color:#a2e4d7}
main{width:min(92%,1360px);margin:30px auto}header button{margin-left:auto;color:#092f35}
h1{font-size:clamp(30px,3vw,46px)}.heading small{font-size:15px}
.focus{background:white;display:grid;grid-template-columns:1fr 1.2fr;gap:1px;border:1px solid #c6dedb;margin:22px 0}
.focus>div{padding:24px;min-width:0}.focus>div:first-child{background:#e4f0ed}
.focus h2{font-size:24px;overflow-wrap:anywhere;letter-spacing:-.03em;margin-top:6px}
.focus .bars{display:grid;gap:6px}
.bars button{display:grid;grid-template-columns:8em 1fr 3em;gap:12px;align-items:center;padding:5px 7px;border:0;text-align:left;font-size:14px}
.bars button:disabled{cursor:default;color:#526763}.bars b{text-align:right}
.bars i{background:#edf3f2;display:block;height:12px}.bars em{display:block;height:100%}
.filter{margin:14px 0;gap:10px}.filter button{padding:7px 13px}
td:last-child{white-space:normal;overflow-wrap:anywhere;min-width:170px}
tbody td:first-child{overflow-wrap:anywhere;max-width:29em;white-space:normal}
.levels{display:flex;gap:12px;align-items:flex-end;overflow:auto;padding:15px 0}
.levels button{display:grid;gap:5px;justify-items:center;min-width:76px;padding:8px;background:transparent;border:0}
.levels button:hover{background:#e4f0ed}.levels i{display:block;width:34px;background:#007a73}
section{min-width:0}.scroll{max-height:64vh}thead{position:sticky;top:0}
#pageswitch{display:flex;gap:12px;align-items:center;justify-content:end}
nav button{padding-inline:12px}.filter input{width:min(100%,360px)}
@media(max-width:720px){.focus{grid-template-columns:1fr}.focus>div{padding:14px}
header{gap:10px;padding:12px 4vw}header button{font-size:13px}header span{display:none}
.bars button{gap:6px;grid-template-columns:7.5em 1fr 2em}td,th{padding:11px}main{margin-block:20px}
nav button{padding-inline:8px}.filter input{width:100%}}
@media print{header button,#pageswitch{display:none}.scroll{max-height:none}
.bars button{display:grid}thead{position:static}section[hidden]{display:block}td:last-child{min-width:0}}
</style>"""


def project_report(report):
    """A route-first triage report with local filtering and no network requests."""
    from collections import Counter
    pages = report["pages"]
    totals = Counter(item["code"] for p in pages for item in p["findings"])
    counts = Counter(p["priority"] for p in pages)
    checks = {item["code"]:item["check"] for p in pages for item in p["findings"]}
    first = pages[0]
    titles = ["Index risk", "Impact", "Inspect", "No hints"]
    colors = ["#ba4026", "#bb7524", "#007a73", "#53838b"]
    bars = []
    for i, label in enumerate(titles):
        n = counts["P"+str(i)]
        bars.append(f'<button data-level="P{i}" {"" if n else "disabled"}>P{i} {label}'
                    f'<i><em style="width:{100*n/len(pages):.2f}%;background:{colors[i]}"></em></i><b>{n}</b></button>')
    labels = {
        "Pages": (["Route","Priority","Clicks exposed","Clicks lost","Events lost","Review"],
                  [(p["path"],p["priority"],p["exposed_clicks"],p["lost_clicks"],p["lost_events"],
                    ", ".join(dict.fromkeys(p["reasons"]+[f["code"] for f in p["findings"]])) or None) for p in pages]),
        "Architecture": (["Route","Depth","Inbound","Weight","Nofollow","Similar page","Unverified targets"],
                         [(p["path"],p["depth"],p["inbound"],p["internal_weight"],p["nofollow"],
                           p.get("similar_to",{}).get("path"),", ".join(p["unverified_links"]) or None) for p in pages]),
        "Click changes": (["Route","Impression effect","CTR effect","Lost events"],
                          [(p["path"], (p["click_change"] or {}).get("impressions"), (p["click_change"] or {}).get("ctr"),
                            p["lost_events"]) for p in pages if p["lost_clicks"] is not None or p["lost_events"] is not None]),
        "Sitemap": (["File","Entry","Review"],[(s.get("file"),s.get("entry"),s["code"]) for s in report["sitemap_findings"]]),
        "Checks": (["Check","Instances","Action"],[(k,n,checks[k]) for k,n in totals.most_common()]),
    }
    hints = ["Select a priority bar to filter routes. Verify intent before changing index rules.",
             "Depth follows internal links from /. Weight is relative to a site average of 1. Confirm routes on deployment.",
             "Compare final windows. These components explain arithmetic changes, not causation.",
             "Check the local sitemap and its coverage against the export.",
             "Repeated declarations may produce several instances on one page."]
    tabs = "".join(f'<button aria-pressed="{str(i==0).lower()}">{name}</button>' for i,name in enumerate(labels))
    depths = Counter(p["depth"] for p in pages)
    bars_by_depth = []
    peak = max(depths.values())
    for depth in sorted(depths,key=lambda d:(d is None,d)):
        label = "Unreached" if depth is None else f"Depth {depth}"
        n = depths[depth]
        height = max(2, round(90*n/peak))
        bars_by_depth.append(f'<button aria-label="{label}" data-depth="{text(depth)}">{n}'
                             f'<i style="height:{height}px"></i><small>{label}</small></button>')
    chart = '<div class="levels">' + "".join(bars_by_depth) + '</div>'
    panes = "".join("<section"+(" hidden" if i else "")+"><p>"+hints[i]+"</p>"+(chart if i==1 else "")+table(*entry)+"</section>"
                    for i,entry in enumerate(labels.values()))
    reason = next(iter(first["reasons"]), None)
    instruction = {"verify_index_intent":"Confirm whether this route should appear in search.",
                   "index_intent_conflict":"Check robots and noindex against the approved index policy.",
                   "verify_canonical":"Confirm the intended canonical destination.",
                   "events_declined":"Compare key events with search demand.",
                   "clicks_declined":"Review impressions and click-through rate."}.get(reason)
    if not instruction:
        instruction = first["findings"][0]["check"] if first["findings"] else "Confirm status codes and rendered content."
    return (STYLE + AUDIT_STYLE + "<header><b>SerpWeft</b><span>Site review</span>"
            + '<button id="print">Print report</button></header><main><div class="heading"><div><h1>'
            + text(report["origin"].removeprefix("https://")) + "</h1><small>"
            + str(len(pages)) + " pages in " + text(report["build"]) + " (" + text(report["framework"]) + ")</small></div></div>"
            + '<div class="focus"><div><small>First review</small><h2>' + text(first["path"]) + "</h2><p>"
            + text(instruction) + '</p></div><div class="bars">' + "".join(bars) + "</div></div>"
            + '<p>' + " · ".join(name + (" present" if report[name] else " absent") for name in ("robots", "sitemap"))
            + " · " + str(report["skipped"]) + ' files skipped · ' + str(report["traffic_unmatched"])
            + ' unmatched traffic paths</p><nav>' + tabs + '</nav>'
            + '<div class="filter"><input type="search" aria-label="Search" placeholder="Filter this table">'
              '<button id="reset">Clear filters</button><output aria-live="polite"></output></div>'
            + panes + '<div id="pageswitch"><button id="prev">Previous</button><span></span>'
              '<button id="more">Next</button></div><footer>Static HTML only. A dash indicates missing evidence. '
              'Confirm redirects, rendering and intent before editing.</footer></main>' + SCRIPT)

def agent_review(audit, plan, result, trial=None, language="en"):
    """Standalone private landing page. Never embed source text, HTML inputs or external assets."""
    from html import escape

    def t(en, tr):
        return tr if language == "tr" else en

    states = {
        "review_scope": t("Resolve missing owners", "Eksik sahipleri belirleyin"),
        "human_review": t("Review the plan", "Planı inceleyin"),
        "approve_candidate": t("Review the candidate", "Aday değişikliği inceleyin"),
        "verify_devices_and_git": t(
            "Check devices and Git", "Cihaz ve Git kontrollerini yapın"
        ),
        "stop": t("Resolve the regression", "Gerilemeyi giderin"),
    }
    title = states[result["next_step"]]
    origin = escape(audit["origin"])
    links = {
        "audit.html": t("Page audit", "Sayfa denetimi"),
        "studio.html": t("Search intent", "Arama niyeti"),
        "plan.json": t("Source plan", "Kaynak planı"),
        "candidate.json": t("Candidate", "Aday"),
        "rehearsal.json": t("Rehearsal", "Prova"),
        "after.json": t("Verified plan", "Doğrulanan plan"),
        "PR.md": t("PR draft", "PR taslağı"),
    }
    nav = "".join(
        f'<a href="{k}">{label} ↗</a>'
        for k, label in links.items()
        if k in result["files"]
    )
    pages = {p["path"]: p for p in audit["pages"]}
    evidence = ""
    if trial:
        comparison = trial.get("comparison") or {}
        evidence = f"<p>{t('Cleared', 'Giderilen')} <b>{len(comparison.get('cleared', []))}</b> · {t('New', 'Yeni')} <b>{len(comparison.get('introduced', []))}</b> · {t('Remaining', 'Kalan')} <b>{comparison.get('remaining', '—')}</b></p>"
        if trial["blocking"]:
            reasons = [trial["diagnostic"], *comparison.get("reasons", [])]
            evidence += (
                '<p class="risk">' + escape(" · ".join(filter(None, reasons))) + "</p>"
            )
    if result.get("candidate_sha256"):
        evidence += (
            "<p>SHA-256 <code>" + escape(result["candidate_sha256"]) + "</code></p>"
        )
    if plan["unresolved"] or plan["skipped"]:
        evidence += f'<p class="risk">{t("Unresolved", "Eşleştirilemedi")} {len(plan["unresolved"])} · {t("Skipped", "Atlandı")} {plan["skipped"]}</p>'
    tasks = []
    for i, task in enumerate(plan["tasks"]):
        source = escape(task["source"])
        priority = escape(task["priority"])
        affected = len(task["routes"])
        known = task["known_clicks"]
        traffic = (
            str(known)
            if not task["unknown_routes"]
            else (str(known) + "+" if known else "—")
        )
        details = []
        for path in task["routes"]:
            page = pages[path]
            codes = sorted({item["code"] for item in page["findings"]})
            loss = page.get("lost_clicks")
            details.append(
                f"<li><code>{escape(path)}</code> · {t('Lost clicks', 'Kaybedilen tıklama')} {loss if loss is not None else '—'}<br>{escape(', '.join(codes)) or '—'}</li>"
            )
        changed = " ✓" if trial and task["source"] in trial["changes"] else ""
        tasks.append(f"""<details {"open" if i == 0 else ""}><summary><b class="{priority}">{priority}</b>
        <code>{source}{changed}</code><span>{affected} {t("routes", "rota")} · {traffic} {t("clicks", "tıklama")}</span></summary>
        <ul>{"".join(details)}</ul></details>""")
    empty = t(
        "No mapped repairs. Check the audit for skipped routes.",
        "Eşleşen görev yok. Denetimde atlanan rotaları kontrol edin.",
    )
    return f"""<!doctype html><html lang="{language}"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
    <title>SerpWeft · {title}</title><style>
    *{{box-sizing:border-box}}body{{margin:0;color:#163142;background:#f4f8fb;font:16px/1.5 "Segoe UI",system-ui,sans-serif;overflow-wrap:anywhere}}
    main{{width:min(1050px,90%);margin:4vh auto}}header,nav,summary{{display:flex;align-items:center;gap:1rem;flex-wrap:wrap}}
    header{{justify-content:space-between;font-weight:600}}header strong{{font-size:24px;letter-spacing:-1px;color:#006459}}
    h1{{letter-spacing:-.045em;font-size:clamp(32px,4.6vw,56px);line-height:1.12;margin:.7em 0 .35em}}
    h2{{letter-spacing:-.03em;font-size:22px}}nav{{margin:24px 0 36px}}a{{color:#065c6f;text-underline-offset:4px}}
    section{{background:white;border-radius:15px;padding:10px 22px 22px}}summary{{cursor:pointer;padding:16px 0}}
    summary:before{{content:"+";font-weight:bold}}details[open] summary:before{{content:"−"}}
    summary span{{margin-left:auto;color:#38566a}}summary b{{font:700 15px Consolas,monospace}}
    details{{border-top:1px solid #dae4eb}}ul{{margin:0 0 18px;padding:12px 20px 12px 38px;background:#eef5f8}}
    li{{padding:5px 0}}code{{font:15px/1.6 Consolas,monospace}}.P0,.risk{{color:#ae2237}}.P1{{color:#954b0a}}
    footer{{margin:24px 0;color:#3e5a6e}}:focus-visible{{outline:3px solid #096985;outline-offset:3px}}
    @media(max-width:550px){{summary span{{margin-left:0;width:100%}}section{{padding:10px 14px}}nav{{gap:.8rem}}}}
    </style><main><header><strong>SerpWeft</strong><code>{origin}</code></header>
    <h1>{title}</h1>{evidence}<nav>{nav}</nav>
    <section><h2>{t("Source files", "Kaynak dosyaları")} ({len(tasks)})</h2>{"".join(tasks) or empty}</section>
    <footer>{t("Baseline findings. A dash means unavailable traffic. A check marks a candidate file. No changes were published.", "Başlangıç bulguları. Çizgi eksik trafiği, onay işareti aday dosyayı belirtir. Değişiklikler yayımlanmadı.")}</footer></main></html>"""

def review_center(data):
    """Offline project selector and URL overlap matrix with no user HTML."""
    import json

    language = data.get("language", "en")
    projects = data["projects"]
    if (
        language not in ("tr", "en")
        or not isinstance(projects, list)
        or not 1 <= len(projects) <= 30
    ):
        raise ValueError("Choose a language and up to 30 projects")
    clean = []
    for item in projects:
        evidence = item["intent"]
        pages = evidence["pages"]
        if not 1 <= len(pages) <= 200 or len(evidence["pairs"]) > 200:
            raise ValueError("Use intent-audit output")
        host = urlsplit(next(iter(pages))).hostname
        paths = {}
        for url in pages:
            u = urlsplit(url)
            if (
                not host
                or u.scheme != "https"
                or u.netloc != host
                or u.query
                or u.fragment
                or not u.path
            ):
                raise ValueError("Expected one site per project")
            paths[url] = u.path

        def count(n):
            if type(n) != int or n < 0:
                raise ValueError("Expected count")
            return n

        pairs = []
        for row in evidence["pairs"]:
            a, b = row["first"], row["second"]
            if a == b or not 0 <= row["overlap"] <= 1:
                raise ValueError("Invalid pair")
            pairs.append(
                [
                    paths[a],
                    paths[b],
                    round(row["overlap"] * 100, 1),
                    count(row["repeated_sections"]),
                    count(row["shared_queries"]) if row["shared_queries"] or
                    (pages[a].get("query_evidence") and pages[b].get("query_evidence")) else None,
                ]
            )
        pairs.sort(key=lambda p: (-(p[4] or 0), -p[2]))
        crawl = item.get("crawl")
        if crawl and crawl["host"] != host:
            raise ValueError("Mismatched crawl")
        history = []
        for r in item.get("history", []):
            if len(history) >= 90:
                raise ValueError("Use up to 90 observations")
            from datetime import date

            day = date.fromisoformat(r["date"]).isoformat()
            if history and history[-1][0] >= day:
                raise ValueError("Expected increasing dates")
            history.append([day, count(r["clicks"]), count(r["conversions"])])
        geo = item.get("geo")
        if geo is not None and geo.get("domain") != host:
            raise ValueError("Mismatched GEO panel")
        if geo is not None:
            from gsc_visibility import geo_track

            geo = count(geo_track(geo)["citation_gaps"]["count"])
        clean.append(
            dict(
                host=host,
                paths=list(paths.values()),
                pairs=pairs,
                history=history,
                geo=geo,
                missing=count(evidence.get("skipped",0))+sum(p["status"] != "observed" for p in pages.values()),
                remaining=count(evidence["remaining"]),
                broken=len(crawl["broken"]) if crawl else None,
                partial=crawl.get("incomplete") is not False if crawl else None,
            )
        )
    payload = json.dumps(clean, allow_nan=False, ensure_ascii=True).replace(
        "<", r"\u003c"
    )
    script = "const db=" + payload + ";" + _CENTER
    key = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    return (
        _CENTER_HTML.replace("@LANG@", language)
        .replace("@KEY@", key)
        .replace("@SCRIPT@", script)
    )


_CENTER_HTML = """<!doctype html><html lang="@LANG@"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-@KEY@'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SerpWeft · Studio</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#142949;background:#f0f4fa;font:16px/1.48 'Segoe UI',system-ui,sans-serif}
header{display:flex;align-items:center;gap:18px;background:#152947;color:white;padding:16px 5vw}header b{font-size:21px;letter-spacing:-.7px}header select{margin-left:auto;color:white;background:#233e65;max-width:52vw}
button,input,select{font:inherit;color:inherit;padding:9px;border:1px solid #bdcae0;background:white;border-radius:6px}
button,select,summary{cursor:pointer}button:hover{border-color:#3349c3}button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid #ee923e;outline-offset:2px}
main{max-width:1360px;margin:auto;padding:24px 5vw}h1{font-size:clamp(26px,4vw,40px);margin:0;letter-spacing:-.04em}h2{font-size:20px;margin:0 0 12px}
p{margin:10px 0 20px}#summary{color:#42597b}.board{display:grid;grid-template-columns:minmax(230px,1fr) minmax(0,2fr);background:white;border-radius:12px;overflow:hidden}
aside,section{padding:24px;min-width:0}aside{background:#e4ebf7}input{width:100%}
#list{max-height:540px;overflow:auto;margin-top:12px}#list button{width:100%;display:flex;justify-content:space-between;gap:8px;text-align:left;border:0;background:none;font:14px/1.6 Consolas,monospace;overflow-wrap:anywhere}
#list button[aria-pressed=true]{background:#263ea5;color:white}#list button:hover{box-shadow:inset 0 0 0 1px #3249bc}
#matrix{display:grid;gap:4px;align-items:stretch;margin:16px 0 8px}#matrix button,#matrix span{display:grid;place-items:center;font-size:13px;font-weight:600;padding:5px 0;min-height:32px;border-radius:4px;border:0;background:#f0f4fa}
#matrix button[aria-pressed=true]{outline:2px solid #ed8934;outline-offset:1px}
#matrix span{background:none;color:#455775}#detail{border-left:4px solid #3b52c4;background:#f1f4ff;padding:18px;margin-top:18px;overflow-wrap:anywhere}#detail b{display:block;font-size:18px}
small{color:#455775}#queue button{display:block;text-align:left;width:100%;margin-top:6px;overflow-wrap:anywhere}details{margin:20px 0}#trend{display:flex;align-items:end;gap:3px;height:125px}#trend button{min-width:0;flex:1;background:#314dc0;border:0;padding:0}#trend button:hover{background:#c65e19}
@media(max-width:760px){.board{display:block}#matrix,#hint{display:none}#list{max-height:165px}aside,section{padding:16px}main{padding:16px 4vw}#detail{margin-top:0}}
@media print{header select,aside,#print{display:none}.board{display:block}#queue{max-height:none}button{break-inside:avoid}}
</style><header><b>SerpWeft</b><select id="project" aria-label="Site"></select></header>
<main><h1 id="heading"></h1><p id="summary"></p><div class="board"><aside><h2 id="pages"></h2><input type="search" id="filter"><div id="list"></div></aside>
<section><h2 id="title"></h2><div id="matrix"></div><small id="hint"></small><div id="detail" aria-live="polite"></div><div id="queue"></div></section></div>
<section id="timeline"><h2 id="traffic"></h2><div id="trend"></div><p id="day"></p></section>
<p><button id="print"></button></p></main><script>@SCRIPT@</script></html>"""

_CENTER = r"""
const tr=document.documentElement.lang==='tr',t=(a,b)=>tr?b:a,$=id=>document.getElementById(id);
const write=(id,s)=>$(id).textContent=s;
const put=(p,tag,s)=>{const el=document.createElement(tag);el.textContent=s;p.append(el);return el};
const click=(p,label,fn)=>{const b=put(p,'button',label);b.onclick=fn;return b};
let site,focusPath='',pair;
write('heading',t('Search intent review','Arama niyeti incelemesi'));
write('pages',t('Pages','Sayfalar'));write('title',t('Shared content','Ortak içerik'));
write('traffic',t('Clicks and conversions','Tıklamalar ve dönüşümler'));
write('print',t('Print report','Raporu yazdır'));$('print').onclick=()=>window.print();
$('filter').placeholder=t('Find a URL','Adres ara');$('filter').setAttribute('aria-label',$('filter').placeholder);
for(const x of db)put($('project'),'option',x.host);
function choose(p){
 pair=p;write('detail','');
 if(!p){write('detail',t('No pair in this view. Check coverage.','Bu görünümde çift yok. Kapsamı kontrol edin.'));return}
 put($('detail'),'b',p[0]+' ↔ '+p[1]);
 put($('detail'),'p',p[2]+'% '+t('overlap','örtüşme')+' · '+p[3]+t(' repeated sections',' ortak bölüm')+' · '+(p[4]===null?t('Query data unavailable','Sorgu verisi yok'):p[4]+t(' shared queries',' ortak sorgu')));
 put($('detail'),'span',p[4]?t('Compare query clicks by URL before changing routes.','Adresleri değiştirmeden önce sorgu tıklamalarını URL bazında karşılaştırın.'):t('Review distinct tasks. Check query evidence before merging.','Kullanıcı görevlerini ayırın. Birleştirmeden önce sorgu verilerini kontrol edin.'));
 for(const b of document.querySelectorAll('[data-pair]'))b.setAttribute('aria-pressed',String(+b.dataset.pair===site.pairs.indexOf(p)));
}
function nav(){
 write('list','');
 const q=$('filter').value.toLowerCase();
 for(const path of ['',...site.paths]){
 if(path&&!path.toLowerCase().includes(q))continue;
 const b=click($('list'),path||t('All','Tümü'),()=>{focusPath=path;draw()});
 put(b,'span',site.pairs.filter(p=>!path||p[0]===path||p[1]===path).length);
 b.setAttribute('aria-pressed',String(path===focusPath));
 }
}
function draw(){
 nav();const pairs=site.pairs.filter(p=>!focusPath||p[0]===focusPath||p[1]===focusPath);
 const paths=[...new Set(pairs.flatMap(p=>p.slice(0,2)))].slice(0,10);
 const m=$('matrix');m.replaceChildren();m.style.gridTemplateColumns='repeat('+(paths.length+1)+',minmax(0,1fr))';
 const cell=(p,label,parent)=>{const b=click(parent,label,()=>choose(p));b.dataset.pair=site.pairs.indexOf(p);
 b.title=p[0]+' ↔ '+p[1]+' · '+p[2]+'%';b.setAttribute('aria-label',b.title);return b};
 if(paths.length)put(m,'span','%');
 paths.forEach((p,i)=>put(m,'span',i+1).title=p);
 paths.forEach((a,i)=>{
 put(m,'span',i+1).title=a;
 paths.forEach(b=>{
 const p=pairs.find(x=>(x[0]===a&&x[1]===b)||(x[1]===a&&x[0]===b));
 if(!p){put(m,'span',a===b?'·':'–');return}
 const el=cell(p,Math.round(p[2]),m);
 el.style.background='hsl(230 55% '+(p[2]<65?97-p[2]*.38:48-(p[2]-65)*.8)+'%)';if(p[2]>=65)el.style.color='white';
 })});
 write('hint',paths.map((p,i)=>(i+1)+' '+p).join('   ·   '));
 write('queue','');for(const p of pairs)cell(p,p[2]+'%   '+p[0]+' ↔ '+p[1],$('queue'));
 choose(pairs[0]);
}
function show(){
 site=db[$('project').selectedIndex];focusPath='';$('filter').value='';
 write('summary',[site.host,site.paths.length+t(' pages',' sayfa'),site.pairs.length+t(' pairs',' çift'),site.missing+t(' insufficient',' yetersiz'),site.remaining+t(' omitted',' gösterilmeyen'),site.broken===null?t('No crawl','Tarama yok'):site.broken+t(' broken links',' kırık bağlantı')+(site.partial?t(' (partial)',' (kısmi)'):''),site.geo===null?t('No AI panel','AI paneli yok'):site.geo+t(' citation gaps',' atıf eksiği')].join('   /   '));
 $('timeline').hidden=!site.history.length;write('trend','');write('day','');
 const max=Math.max(1,...site.history.map(r=>r[1]));
 for(const [date,c,v] of site.history){const label=date+' · '+c+t(' clicks',' tıklama')+' · '+v+t(' conversions',' dönüşüm');
 const b=click($('trend'),'',()=>write('day',label));b.title=label;b.setAttribute('aria-label',label);b.style.height=Math.max(2,c*100/max)+'%';write('day',label)}
 draw()
}
$('project').onchange=show;$('filter').oninput=nav;show();
"""
