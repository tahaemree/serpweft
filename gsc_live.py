"""Explicit CLI-only network operations."""

import http.client
import hashlib
import json
import ipaddress
import os
import re
import socket
import ssl
from datetime import datetime, timezone
from urllib.parse import urlsplit, urljoin

from gsc_page import inspect_markup, normalize_url
from gsc_deployment import _header_noindex, deadlines, header_links


def _bounded_gzip(data, limit):
    import zlib
    stream = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        decoded = stream.decompress(data, limit + 1)
    except zlib.error as exc:
        raise ValueError("Invalid gzip response") from exc
    if len(decoded) > limit or not stream.eof or stream.unused_data:
        raise ValueError("Oversized or incomplete gzip response")
    return decoded


def request(url, body=None, headers=None):
    u = urlsplit(url)
    if u.scheme != "https" or u.netloc != u.hostname:
        raise ValueError("HTTPS required")
    address = socket.getaddrinfo(u.hostname, 443, type=socket.SOCK_STREAM)[0][4][0]
    ip = ipaddress.ip_address(address)
    if (
        not ip.is_global
        or ip.is_multicast
        or ip.is_reserved
        or getattr(ip, "ipv4_mapped", None)
    ):
        raise ValueError("Public HTTPS only")
    with socket.create_connection((address, 443), timeout=10) as raw:
        conn = http.client.HTTPSConnection(u.hostname, timeout=10)
        try:
            conn.sock = ssl.create_default_context().wrap_socket(
                raw, server_hostname=u.hostname
            )
            payload = json.dumps(body).encode() if body is not None else None
            conn.request(
                "POST" if payload else "GET",
                u.path + ("?" + u.query if u.query else ""),
                payload,
                {
                    "User-Agent": "SerpWeft",
                    "Accept-Encoding": "gzip",
                    **({"Content-Type": "application/json"} if payload else {}),
                    **(headers or {}),
                },
            )
            response = conn.getresponse()
            limit = 8_000_000
            data = response.read(limit + 1)
            if len(data) > limit:
                raise ValueError("Response too large")
            encoding = response.headers.get("Content-Encoding", "identity")
            if isinstance(encoding, str) and encoding.lower() == "gzip":
                data = _bounded_gzip(data, limit)
            elif isinstance(encoding, str) and encoding != "identity":
                raise ValueError("Unsupported compression")
            charset = "utf-8-sig"
            if isinstance(response.headers, http.client.HTTPMessage) and response.headers.get_content_type() == "text/html":
                charset = response.headers.get_content_charset() or charset
            try:
                return response.status, response.headers, data.decode(charset)
            except LookupError as exc:
                raise ValueError("Unsupported response encoding") from exc
        finally:
            conn.close()


def suspected_screen(title, html):
    """Treat a challenge as an observation gap, never a reason to edit robots."""
    label = " ".join(title.replace("i\u0307", "i").split()).strip(" .!?")
    if label.startswith(("your request has been blocked.", "unsupported client –")):
        return True
    if re.fullmatch(
        r"(?:please )?verify (?:that )?you are (?:a )?human|just a moment|access denied|"
        r"erişim (?:engellendi|reddedildi)|accès refusé|acceso denegado|zugriff verweigert|"
        r"robot olmadığınızı doğrulayın|vérifiez que vous êtes humain", label
    ):
        return True
    return bool(re.fullmatch(r"(captcha|sign in|log in|giriş yap|connexion)(?: [|–-] .+)?", label)
                and re.search(r"(?i)<(?:form|iframe)\b", html))


def _http_evidence(report, headers):
    codes = {x["code"] for x in report["findings"]}
    robots = "\n".join(headers.get_all("X-Robots-Tag", []))
    seen = {}
    for value in headers.get_all("Link", []):
        codes.update(header_links(value, report["metadata"], seen))
    codes.update(deadlines(robots))
    for key, value in seen.items():
        if key.startswith("lang:"):
            report["metadata"]["alternates"].setdefault(key[5:], value)
    if _header_noindex(robots):
        codes.add("noindex")
    canonical = report["metadata"]["resolved_canonical"] or seen.get("canonical")
    if canonical:
        codes.discard("canonical_absent")
    return codes, canonical


def observe(row, *, fetch=None, snapshot=None):
    fetch = fetch or request
    try:
        current = row["url"]
        visited = {current}
        status, headers, html = fetch(current)
        for _ in range(row.get("max_redirects", 0)):
            if status not in (301, 302, 303, 307, 308):
                break
            if not headers.get("Location", "").strip():
                return ["redirect_missing_location"]
            target = urljoin(current, headers.get("Location", ""))
            u = urlsplit(target)
            if (
                u.scheme != "https"
                or u.netloc != urlsplit(current).netloc
                or u.query
                or u.fragment
                or not u.path
                or not target.isascii()
                or not target.isprintable()
                or chr(92) in target
            ):
                return ["redirect_out_of_scope"]
            if target in visited:
                return ["redirect_loop"]
            visited.add(target)
            current = target
            status, headers, html = fetch(current)
        row = dict(row, url=current)
        if status != 200:
            return ["http_" + str(status)]
        report, _ = inspect_markup(row["url"], html, True, full_metadata=True)
        report["metadata"]["url"] = normalize_url(row["url"])
        titles = report["metadata"]["titles"]
        title = " ".join(titles).strip().casefold()
        marker = row.get("required_text")
        if (suspected_screen(title, html)
                or (marker and marker.casefold() not in html.casefold())):
            return ["unobserved", "suspected_interstitial"]
        codes, actual = _http_evidence(report, headers)
        issues = sorted(
            codes
            & {
                "multiple_canonicals",
                "unavailable_after_invalid",
                "header_canonical_conflict",
                "header_hreflang_conflict",
                "header_link_invalid",
                "meta_refresh_instant",
                "unavailable_after_expired",
            }
        )
        if ("noindex" in codes) == row["indexable"]:
            issues.append("index_intent")
        if "alternates" in row and row["alternates"] != report["metadata"]["alternates"]:
            issues.append("hreflang")
        if "schema_types" in row and set(row["schema_types"]) != set(report["metadata"]["schema_types"]):
            issues.append("structured_data")
        expected = row["canonical"]
        if actual != (normalize_url(expected) if expected else None):
            issues.append("canonical")
        if snapshot is not None:
            meta = report["metadata"]
            snapshot.update(title=titles, canonical=actual, noindex="noindex" in codes,
                            description=meta.get("descriptions"),headings=meta.get("headings"),
                            links=sorted(meta.get("links",[])),copy_signals=meta.get("_copy"),
                            hreflang=report["metadata"]["alternates"],
                            schema=sorted(report["metadata"]["schema_types"]))
        if "title" in row and report["metadata"]["titles"] != [row["title"]]:
            issues.append("title")
        if (len(visited) > 1 or row.get("expected_final")) and current != row.get("expected_final"):
            issues.append("unexpected_redirect")
        return issues
    except (OSError, ValueError, http.client.HTTPException):
        return ["unobserved"]


def watch(data, now=None):
    revision = data["commit"]
    age = (
        (now or datetime.now(timezone.utc))
        - datetime.fromisoformat(data["published_at"])
    ).total_seconds()
    pages, budget = data["pages"], data["budget"]
    if (
        not re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", revision)
        or age < 0
        or type(budget) != int
        or not isinstance(pages, list)
        or not 1 <= len(pages) <= budget <= 20
    ):
        raise ValueError("Invalid watch scope")
    allowed = os.getenv("SERPWEFT_WATCH_HOSTS", "").split(",")
    for row in pages:
        url = row["url"]
        u = urlsplit(url)
        if (
            u.hostname not in allowed
            or u.scheme != "https"
            or u.netloc != u.hostname
            or not u.path
            or u.fragment
            or u.query
            or "\\" in url
            or not url.isascii()
            or not url.isprintable()
            or type(row["indexable"]) != bool
            or "canonical" not in row
            or not isinstance(row.get("alternates", {}), dict)
            or not isinstance(row.get("schema_types", []), list)
            or not all(type(k) is str for k in row.get("schema_types", []))
            or type(row.get("clicks", 0)) is not int or row.get("clicks", 0) < 0
            or ("required_text" in row and (type(row["required_text"]) is not str
                or not row["required_text"].strip() or len(row["required_text"]) > 256))
        ):
            raise ValueError("Invalid watch target")
    if any(
        type(p.get("max_redirects", 0)) is not int
        or not 0 <= p.get("max_redirects", 0) <= 3
        for p in pages
    ):
        raise ValueError("Invalid redirect bound")
    if sum(1 + p.get("max_redirects", 0) for p in pages) > budget:
        raise ValueError("Budget must cover redirect hops")
    previous = data.get("previous", {})
    scope = hashlib.sha256(
        json.dumps(
            [revision, data["published_at"], pages, data.get("checkpoints")],
            sort_keys=True,
        ).encode()
    ).hexdigest()
    if previous and previous["scope"] != scope:
        raise ValueError("Watch scope changed")
    minute = int(age // 60)
    if minute < previous.get("minute", 0):
        raise ValueError("Watch clock moved backwards")
    schedules = [
        row.get("checkpoints", data.get("checkpoints", [15, 1440])) for row in pages
    ]
    for times in schedules:
        if (
            not isinstance(times, list)
            or not times
            or any(
                type(t) is not int or t not in (5, 15, 60, 1440, 10080, 20160, 40320)
                for t in times
            )
            or times != sorted(set(times))
        ):
            raise ValueError("Invalid checkpoints")
    states = previous.get(
        "states",
        [
            {"status": "pending", "completed": [], "missed": [], "issues": []}
            for _ in pages
        ],
    )
    result = []
    requests = 0
    for row, times, old in zip(pages, schedules, states, strict=True):
        state = dict(old)
        result.append(state)
        due = [
            t
            for t in times
            if t <= minute and t not in old["completed"] + old["missed"]
        ]
        if not due:
            continue
        point = due[-1]
        state["missed"] = old["missed"] + due[:-1]
        same = old.get("checkpoint") == point
        if same and minute < old.get("retry_at", 0):
            continue
        state.pop("retry_at", None)
        attempt = old["attempt"] + 1 if same else 1
        requests += 1
        if row.get("max_redirects"):

            def counted(url):
                nonlocal requests
                requests += 1
                return request(url)

            requests -= 1
            issues = observe(row, fetch=counted)
        else:
            issues = observe(row)
        if any(code.startswith(("http_", "redirect_")) for code in issues):
            issues = sorted(
                set(issues)
                | {
                    code
                    for code in old["issues"]
                    if not code.startswith("http_") and code not in ("unobserved", "suspected_interstitial")
                }
            )
        unavailable = any(
            code in ("unobserved", "http_429") or code.startswith("http_5")
            for code in issues
        )
        state.update(checkpoint=point, attempt=attempt, observed_at=minute)
        if unavailable:
            state["issues"] = sorted(
                set(issues)
                | {
                    c
                    for c in old["issues"]
                    if not c.startswith("http_") and c not in ("unobserved", "suspected_interstitial")
                }
            )
            if attempt < 3:
                state.update(
                    status="retry_pending",
                    retry_at=minute + (5 if attempt == 1 else 15),
                )
                continue
            state["status"] = "unreachable"
            state["missed"].append(point)
        else:
            state.update(
                issues=issues,
                status="drift_detected" if issues else "verified",
                completed=old["completed"] + [point],
            )
    incidents = sorted(
        f"{i}:{code}" for i, state in enumerate(result) for code in state["issues"]
    )
    prior = set(previous.get("incidents", []))
    return dict(
        scope=scope,
        commit=revision,
        published_at=data["published_at"],
        targets=[hashlib.sha256(r["url"].encode()).hexdigest() for r in pages],
        priority=sorted(incidents, key=lambda key: (-pages[int(key.split(":")[0])].get("clicks",0),key)),
        minute=minute,
        states=result,
        completed=sorted(
            t
            for t in set().union(*schedules)
            if all(t in st["completed"] for st, ts in zip(result, schedules) if t in ts)
        ),
        missed=sorted(set().union(*(st["missed"] for st in result))),
        requests=requests,
        incidents=incidents,
        new_alerts=sorted(set(incidents) - prior),
        resolved=sorted(prior - set(incidents)),
        history=(
            previous.get("history", [])
            + (
                [dict(minute=minute, requests=requests, incidents=incidents)]
                if requests
                else []
            )
        )[-100:],
    )


ENDPOINTS = {
    "ahrefs_backlinks": "https://api.ahrefs.com/v3/site-explorer/backlinks-stats",
    "dataforseo_backlinks": "https://api.dataforseo.com/v3/backlinks/summary/live",
    "ahrefs": "https://api.ahrefs.com/v3/site-explorer/domain-rating",
    "semrush": "https://api.semrush.com/",
    "seranking": "https://api.seranking.com/v1/backlinks/summary",
    "dataforseo": "https://api.dataforseo.com/v3/dataforseo_labs/google/domain_rank_overview/live",
    "pagespeed": "https://www.googleapis.com/pagespeedonline/v5/runPagespeed",
    "crux": "https://chromeuxreport.googleapis.com/v1/records:queryRecord",
}


def _reserve(plan, *, schedule=None):
    import sqlite3
    from contextlib import closing
    from pathlib import Path

    path = Path(os.getenv("SERPWEFT_LEDGER", ""))
    if (
        not path.is_absolute()
        or path.is_symlink()
        or path.resolve().is_relative_to(Path.cwd().resolve())
    ):
        raise ValueError("Use an absolute private ledger outside the working directory")
    daily = int(os.environ["SERPWEFT_DAILY_CENTS"])
    monthly = int(os.environ["SERPWEFT_MONTHLY_CENTS"])
    if schedule is None:
        token = os.getenv("SERPWEFT_APPROVE", "")
        expires, nonce, signature = (token.split(".") + ["", ""])[:3]
        if (
            not expires.isdecimal()
            or not re.fullmatch("[0-9a-f]{32}", nonce)
            or token != _approval(plan, expires, nonce)
        ):
            raise ValueError("Approve this exact request")
    elif not schedule or schedule != os.getenv("SERPWEFT_DAILY_SAMPLE_SHA256"):
        raise ValueError("Approve the exact schedule")
    cost = plan["estimated_cents"]
    try:
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            now = datetime.now(timezone.utc)
            if schedule is not None:
                today = now.date().isoformat()
                if plan["panel"]["dates"] != [today] or not plan["start"] <= today <= plan["end"]:
                    raise ValueError("Outside approved dates")
                signature = schedule + ":" + today
            elif not 0 < int(expires) - now.timestamp() <= 600:
                raise ValueError("Approval expired")
            db.execute(
                "CREATE TABLE IF NOT EXISTS reservations(id TEXT PRIMARY KEY, day TEXT, cents INTEGER)"
            )
            day = now.date().isoformat()
            used_day, used_month = db.execute(
                "SELECT coalesce(sum(case when day=? then cents end),0),coalesce(sum(cents),0) FROM reservations WHERE day LIKE ?",
                (day, day[:7] + "%"),
            ).fetchone()
            if used_day + cost > daily or used_month + cost > monthly:
                raise ValueError("Provider budget exceeded")
            if "SERPWEFT_USER_DAILY_CENTS" in os.environ:
                user = os.getenv("SERPWEFT_BUDGET_USER", "")
                if not re.fullmatch("[a-zA-Z0-9_-]{1,80}", user):
                    raise ValueError("Budget identity required")
                limit = int(os.environ["SERPWEFT_USER_DAILY_CENTS"])
                db.execute("CREATE TABLE IF NOT EXISTS user_daily(actor TEXT, day TEXT, cents INTEGER, PRIMARY KEY(actor,day))")
                prior = db.execute("SELECT cents FROM user_daily WHERE actor=? AND day=?", (user, day)).fetchone()
                total = cost + (prior[0] if prior else 0)
                if total > limit:
                    raise ValueError("User budget exceeded")
                db.execute("INSERT OR REPLACE INTO user_daily VALUES(?,?,?)", (user, day, total))
            db.execute("INSERT INTO reservations VALUES(?,?,?)", (signature, day, cost))
            return dict(
                reserved_cents=cost,
                daily_remaining=daily - used_day - cost,
                monthly_remaining=monthly - used_month - cost,
            )
    except sqlite3.Error:
        raise ValueError("Approval consumed or ledger unavailable") from None


def _approval(plan, expires, nonce):
    payload = json.dumps([plan, expires, nonce], sort_keys=True).encode()
    return ".".join([expires, nonce, hashlib.sha256(payload).hexdigest()])


def _preview(plan):
    import secrets

    expires = str(int(datetime.now(timezone.utc).timestamp()) + 600)
    return dict(
        plan, approval=_approval(plan, expires, secrets.token_hex(16)), requests=0
    )


def provider_batch(data):
    items, limit = data["items"], data["budget_cents"]
    if (
        not isinstance(items, list)
        or not 1 <= len(items) <= 20
        or type(limit) is not int
    ):
        raise ValueError("Expected 1 to 20 provider jobs and a budget")
    jobs = []
    for item in items:
        job = provider(dict(item, execute=False, budget_cents=limit))
        job.pop("approval")
        job.pop("requests")
        if job in jobs:
            raise ValueError("Duplicate job")
        jobs.append(job)
    total = sum(job["estimated_cents"] for job in jobs)
    if total > limit:
        raise ValueError("Batch exceeds budget")
    plan = dict(jobs=jobs, estimated_cents=total, budget_cents=limit)
    if data.get("execute") is not True:
        return _preview(plan)
    for job in jobs:
        _credential(job["provider"])
    receipt = _reserve(plan)
    results = []
    for i, item in enumerate(items):
        try:
            results.append(
                _provider(dict(item, execute=True, budget_cents=limit), receipt)
            )
        except ValueError:
            return dict(
                results=results,
                budget=receipt,
                failed_index=i,
                blocking=1,
                requests=i + 1,
            )
    return dict(results=results, budget=receipt, requests=len(items), blocking=0)


def _credential(name):
    name = name.removesuffix("_backlinks")
    key = os.environ["SERPWEFT_" + name.upper() + "_KEY"]
    if not key or not key.isascii() or not key.isprintable():
        raise ValueError("Invalid credential")
    return key


def provider(data):
    return _provider(data, None)


def _provider(data, batch_receipt):
    from datetime import date
    from urllib.parse import urlencode
    import csv
    import io

    name = data["provider"]
    endpoint = ENDPOINTS[name]
    target = data["target"]
    cost, limit = data["estimated_cents"], data["budget_cents"]
    if type(cost) != int or type(limit) != int or not 0 <= cost <= limit:
        raise ValueError("Check estimated cost and budget")
    if name not in ("pagespeed", "crux") and cost == 0:
        raise ValueError("Positive cost estimate required")
    u = urlsplit(target)
    host = u.hostname
    if (
        not host
        or u.scheme != "https"
        or u.netloc != host
        or not re.fullmatch(r"[a-z0-9.-]+", host)
        or not u.path
        or u.query
        or u.fragment
        or "\\" in target
        or not target.isprintable()
    ):
        raise ValueError("Clean HTTPS URL required")
    if name not in ("pagespeed", "crux") and u.path != "/":
        raise ValueError("Supply site root for domain reports")
    day = date.fromisoformat(data["as_of"]).isoformat() if name in ("ahrefs","ahrefs_backlinks") else None
    device = data.get("device", "mobile")
    market = data.get("database", "us")
    location = data.get("location_code", 2840)
    language = data.get("language", "en")
    if (
        device not in ("mobile", "desktop")
        or type(location) != int
        or location <= 0
        or not re.fullmatch("[a-z]{2}", market)
        or not re.fullmatch("[a-z]{2}", language)
    ):
        raise ValueError("Invalid market or device")
    count=data.get("row_limit",10)
    if type(count) is not int or not 1<=count<=1000:
        raise ValueError("Invalid row limit")
    plan = dict(
        row_limit=count if name=="semrush" else None,
        columns="Ph,Po,Ur,Pp,Nq,Kd,In,Fk" if name=="semrush" else None,
        provider=name,
        target=target,
        endpoint=endpoint,
        estimated_cents=cost,
        budget_cents=limit,
        as_of=day,
        device=device if name in ("crux", "pagespeed") else None,
        database=market if name == "semrush" else None,
        location_code=location if name == "dataforseo" else None,
        language=language if name == "dataforseo" else None,
    )
    if data.get("execute") is not True:
        return _preview(plan)
    if not os.getenv("SERPWEFT_APPROVE"):
        raise ValueError("Approve this exact request")
    key = _credential(name)
    reservation = batch_receipt if batch_receipt is not None else _reserve(plan)
    params, headers, body = {}, {}, None
    if name in ("ahrefs","ahrefs_backlinks"):
        params = dict(target=host, date=day, output="json")
        headers["Authorization"] = "Bearer " + key
    elif name == "seranking":
        params = dict(target=host, mode="host", output="json")
        headers["Authorization"] = "Token " + key
    elif name == "dataforseo_backlinks":
        headers["Authorization"] = "Basic " + key
        body = [dict(target=host)]
    elif name == "dataforseo":
        headers["Authorization"] = "Basic " + key
        body = [dict(target=host, location_code=location, language_code=language)]
    elif name == "semrush":
        params = dict(
            type="domain_organic",
            key=key,
            domain=host,
            database=market,
            display_limit=count,
            export_columns=plan["columns"],
        )
    elif name == "pagespeed":
        params = dict(url=target, strategy=device, key=key)
    else:
        params = dict(key=key)
        body = dict(url=target, formFactor="PHONE" if device == "mobile" else "DESKTOP")
    try:
        status, _, text = request(
            endpoint + ("?" + urlencode(params) if params else ""), body, headers
        )
        if status != 200 or key in text or text.startswith("ERROR"):
            raise ValueError
        if name == "semrush":
            rows = csv.reader(io.StringIO(text), delimiter=";")
            width=len(next(rows,[]))
            if width not in (3,8):
                raise ValueError
            result=[]
            for fields in rows:
                if len(fields)!=width:
                    raise ValueError
                q,p,url=fields[:3]
                item=dict(keyword=q,position=int(p),url=url)
                if width==8:
                    for key,value in zip(("previous_position","volume","difficulty"),fields[3:6]):
                        item[key]=float(value) if value and value!="-" else None
                    item.update(intent=fields[6],serp_features=fields[7])
                result.append(item)
                if len(result)==count:
                    break
        else:
            result = json.loads(text)
            if not isinstance(result, dict) or "error" in result:
                raise ValueError
            if name in ("dataforseo","dataforseo_backlinks") and (
                result.get("status_code") != 20000 or result.get("tasks_error", 0)
            ):
                raise ValueError
            if name == "pagespeed":
                result = result["lighthouseResult"]
        response = dict(
            plan,
            requests=1,
            budget=reservation,
            fetched_at=datetime.now(timezone.utc).isoformat(),
            result=result,
        )
        return dict(response, observations=normalize_provider(response))
    except (
        http.client.HTTPException,
        OSError,
        ValueError,
        csv.Error,
        KeyError,
        TypeError,
        AttributeError,
    ):
        raise ValueError("Provider request failed") from None


def normalize_provider(response):
    import math

    name = response["provider"]
    if name not in ENDPOINTS or response.get("endpoint") != ENDPOINTS[name]:
        raise ValueError("Unknown source")
    target = response.get("target")
    if not isinstance(target, str) or not target or not target.isprintable() or any(c.isspace() for c in target):
        raise ValueError("Missing target")
    scoped = urlsplit(target if "://" in target else "https://" + target)
    if (not scoped.hostname or scoped.scheme != "https" or scoped.netloc != scoped.hostname
            or not re.fullmatch(r"[a-z0-9.-]+", scoped.hostname) or scoped.query or scoped.fragment
            or (name not in ("pagespeed", "crux") and scoped.path not in ("", "/"))):
        raise ValueError("Invalid target")
    fetched = datetime.fromisoformat(response["fetched_at"])
    if fetched.tzinfo is None:
        raise ValueError("Missing observation timezone")
    scope = {
        k: response.get(k)
        for k in ("target", "as_of", "device", "database", "location_code", "language")
    }
    if name not in ("crux", "pagespeed"):
        scope["target"] = scoped.hostname
    if scope["as_of"] is not None:
        from datetime import date
        if date.fromisoformat(scope["as_of"]).isoformat() != scope["as_of"]:
            raise ValueError("Expected ISO date")
    result = response["result"]
    metrics = []
    reported = None

    def valid(v):
        return type(v) in (int, float) and 0 <= v <= 1e18 and math.isfinite(v)

    def record(metric, value, unit, **dimensions):
        if value is None:
            return
        if (not valid(value) or (unit == "score" and value > 100)
                or (unit == "fraction" and value > 1)
                or (unit in ("count", "rank") and value != int(value))
                or (unit == "rank" and value < 1)):
            raise ValueError("Metric outside its domain")
        metrics.append(dict(metric=metric, value=value, unit=unit, **dimensions))

    if name == "semrush":
        for item in result[:1000]:
            if (
                isinstance(item.get("keyword"), str)
                and isinstance(item.get("url"), str)
                and item.get("position") is not None
            ):
                extra = {}
                for key in ("previous_position", "volume", "difficulty", "intent", "serp_features"):
                    value = item.get(key)
                    if value is None:
                        continue
                    if key in ("intent", "serp_features"):
                        if not isinstance(value, str) or len(value)>1024 or not value.isprintable():
                            raise ValueError("Invalid keyword dimension")
                    elif (not valid(value) or (key=="difficulty" and value>100)
                          or (key!="difficulty" and value!=int(value))):
                        raise ValueError("Invalid keyword measure")
                    extra[key] = value
                record(
                    "organic_position",
                    item["position"],
                    "rank",
                    keyword=item["keyword"],
                    url=item["url"], **extra,
                )
    elif name == "ahrefs_backlinks":
        stats = result["metrics"]
        record("backlinks", stats["live"], "count")
        record("refdomains", stats["live_refdomains"], "count")
    elif name == "dataforseo_backlinks":
        if result["status_code"] != 20000 or result.get("tasks_error",0) or len(result["tasks"])!=1:
            raise ValueError("Expected a successful backlink task")
        task=result["tasks"][0]
        if task["status_code"]!=20000 or len(task["result"])!=1:
            raise ValueError("Missing backlink result")
        stats=task["result"][0]
        if stats["target"]!=scoped.hostname:
            raise ValueError("Unexpected backlink target")
        record("backlinks", stats["backlinks"], "count")
        record("refdomains", stats["referring_domains"], "count")
        if valid(result.get("cost")):
            reported=result["cost"]
    elif name == "ahrefs":
        record(
            "domain_rating",
            (result.get("domain_rating") or {}).get("domain_rating"),
            "score",
        )
    elif name == "seranking":
        if "summary" in result:
            rows = result["summary"]
            if not isinstance(rows, list):
                raise ValueError("Invalid summary")
            matches = [r for r in rows if isinstance(r, dict)
                       and isinstance(r.get("target"), str)
                       and r["target"].casefold() == scoped.hostname]
            if len(matches) != 1 or not {"backlinks", "refdomains"} <= matches[0].keys():
                raise ValueError("Expected one complete summary for this host")
            result = matches[0]
        for key in ("backlinks", "refdomains", "referring_domains"):
            record(key, result.get(key), "count")
    elif name == "pagespeed":
        for key, category in result.get("categories", {}).items():
            if key in ("performance", "accessibility", "seo", "best-practices"):
                record(key, category.get("score"), "fraction")
    elif name == "crux":
        for key, field in result.get("record", {}).get("metrics", {}).items():
            if key in (
                "largest_contentful_paint",
                "interaction_to_next_paint",
                "cumulative_layout_shift",
            ):
                val = field.get("percentiles", {}).get("p75")
                if isinstance(val, str) and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", val):
                    val = float(val)
                record(
                    key,
                    val,
                    "ratio" if key == "cumulative_layout_shift" else "ms",
                    percentile=75,
                )
    else:
        if valid(result.get("cost")):
            reported = result["cost"]
        for task in result.get("tasks") or []:
            for group in task.get("result") or []:
                for item in group.get("items") or []:
                    organic = (item.get("metrics") or {}).get("organic") or {}
                    record("ranking_keywords", organic.get("count"), "count")
                    record("estimated_traffic", organic.get("etv"), "estimate")
    return dict(
        schema="serpweft-observations/1",
        provider=name,
        scope=scope,
        fetched_at=fetched.isoformat(),
        metrics=metrics,
        reported_cost_usd=reported,
        status="observed" if metrics else "unmapped",
    )


def watch_plan(data):
    from pathlib import Path
    from gsc_verify import _sitemap_root

    root = _sitemap_root(Path(data["sitemap"]))
    if root.tag.split("}")[-1] != "urlset":
        raise ValueError("Use one local urlset")
    allowed = os.getenv("SERPWEFT_WATCH_HOSTS", "").split(",")
    weights = data.get("clicks", {})
    if any(type(v) is not int or v < 0 for v in weights.values()):
        raise ValueError("Invalid clicks")
    urls = set()
    for node in root.findall("{*}url"):
        url = (node.findtext("{*}loc") or "").strip()
        u = urlsplit(url)
        if (
            u.scheme != "https"
            or not u.hostname
            or u.hostname not in allowed
            or u.netloc != u.hostname
            or not u.path
            or u.query
            or u.fragment
            or chr(92) in url
            or not url.isascii()
            or not url.isprintable()
        ):
            raise ValueError("Sitemap outside allowed hosts")
        urls.add(url)
    if not 1 <= len(urls) <= 50000:
        raise ValueError("Invalid sitemap size")
    pages = [
        dict(url=u, canonical=u, indexable=True, clicks=weights.get(u,0))
        for u in sorted(urls, key=lambda u: (-weights.get(u, 0), u))
    ]
    changes = {}
    if "previous_sitemap" in data:
        prior = watch_plan({k:v for k,v in data.items() if k not in ("previous_sitemap","sitemap")}
                           | {"sitemap":data["previous_sitemap"]})
        old = {r["url"] for batch in prior["batches"] for r in batch["pages"]}
        changes = dict(added=sorted(urls-old), removed=sorted(old-urls,key=lambda u:(-weights.get(u,0),u)))
    return dict(
        sitemap_changes=changes,
        requests=0,
        batches=[
            dict(
                commit=data["commit"],
                published_at=data["published_at"],
                budget=len(pages[i : i + 20]),
                pages=pages[i : i + 20],
            )
            for i in range(0, len(pages), 20)
        ],
    )


def notify_counts(report):
    """Explicit scheduler opt-in. Never send URLs, titles, identifiers or evidence."""
    new = len(report["new_alerts"])
    resolved = len(report["resolved"])
    if not new and not resolved:
        return
    text = f"SerpWeft · {new} new alerts · {resolved} resolved"
    channel = os.getenv("SERPWEFT_NOTIFY")
    if channel in ("slack", "discord"):
        endpoint = os.environ["SERPWEFT_WEBHOOK"]
        host, key = {
            "slack": ("hooks.slack.com", "text"),
            "discord": ("discord.com", "content"),
        }[channel]
        if urlsplit(endpoint).hostname != host:
            raise ValueError("Invalid notification destination")
        if not 200 <= request(endpoint, {key: text})[0] < 300:
            raise ValueError("Notification failed")
    elif channel == "email":
        import smtplib
        from email.message import EmailMessage

        msg = EmailMessage()
        msg["Subject"] = "SerpWeft watch"
        msg["From"] = os.environ["SERPWEFT_MAIL_FROM"]
        msg["To"] = os.environ["SERPWEFT_MAIL_TO"]
        msg.set_content(text)
        with smtplib.SMTP_SSL(
            os.environ["SERPWEFT_SMTP_HOST"],
            465,
            timeout=10,
            context=ssl.create_default_context(),
        ) as server:
            server.login(
                os.environ["SERPWEFT_SMTP_USER"], os.environ["SERPWEFT_SMTP_PASSWORD"]
            )
            server.send_message(msg)
    elif channel:
        raise ValueError("Unknown channel")

def incident_history(data):
    """Consolidate only observed checkpoints. Absent routes do not prove recovery."""
    active = {}
    records = []
    last = None
    for report in data["reports"]:
        stamp = datetime.fromisoformat(report["published_at"]).timestamp() + 60*report["minute"]
        if last is not None and stamp < last:
            raise ValueError("Order reports by observation time")
        last = stamp
        for target, state in zip(report["targets"], report["states"], strict=True):
            if state.get("observed_at") != report["minute"]:
                continue
            if state["status"] not in ("drift_detected", "verified"):
                continue
            codes = set(state["issues"])
            for key in list(active):
                if key[0] == target and key[1] not in codes:
                    active.pop(key)["resolved_on"] = report["commit"]
            for code in sorted(codes):
                key = (target,code)
                if key not in active:
                    active[key] = dict(target=target,code=code,first_seen=report["commit"],
                                       resolved_on=None,commits=[])
                    records.append(active[key])
                commits = active[key]["commits"]
                if report["commit"] not in commits:
                    commits.append(report["commit"])
    return dict(events=records, unresolved=len(active))

def crawl_many(data):
    """Parallelize distinct hosts, never parallelize requests to a single host."""
    from concurrent.futures import ThreadPoolExecutor
    jobs = data["sites"]
    if (not isinstance(jobs, list) or not 1 <= len(jobs) <= 4
            or len({j["host"] for j in jobs}) != len(jobs)
            or any(j.get("authorized") is not True or j["host"] not in
                   os.getenv("SERPWEFT_WATCH_HOSTS","").split(",") for j in jobs)):
        raise ValueError("Choose up to four distinct authorized hosts")
    runs = [j["run_id"] for j in jobs if "run_id" in j]
    if len(set(runs)) != len(runs):
        raise ValueError("Use unique checkpoint names")
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        return dict(sites=dict(zip((j["host"] for j in jobs), pool.map(crawl, jobs))))


def _retry_deadline(headers, now):
    from email.utils import parsedate_to_datetime
    value = headers.get("Retry-After","").strip()
    try:
        until = now+int(value) if value.isdecimal() else int(parsedate_to_datetime(value).timestamp())
        return max(now+60, until)
    except (ValueError, TypeError, OverflowError, OSError):
        return now+900


def crawl(data, *, renderer=None):
    """Read an explicitly authorized site's public links in bounded breadth-first order."""
    from collections import defaultdict, deque
    from time import sleep
    from gsc_deployment import parse_rules, _robots_disallowed

    host = data["host"]
    budget, depth = data["budget"], data.get("depth", 3)
    interval = data.get("delay_ms", 1000)
    limit = data.get("link_limit",2000)
    if type(limit) is not int or not 1 <= limit <= 10000:
        raise ValueError("Expected link_limit in 1..10000")
    if (data.get("authorized") is not True or host not in os.getenv("SERPWEFT_WATCH_HOSTS","").split(",")
            or not re.fullmatch(r"[a-z0-9.-]+",host) or type(budget) is not int or not 2 <= budget <= 5000
            or type(depth) is not int or not 0 <= depth <= 30 or type(interval) is not int
            or not 500 <= interval <= 60000):
        raise ValueError("Invalid crawl scope")

    def permitted(url):
        u=urlsplit(url)
        return (u.scheme=="https" and u.netloc==host and u.path.startswith("/")
                and (not u.query or (data.get("pagination") is True and re.fullmatch(r"page=[1-9][0-9]{0,4}", u.query)))
                and not u.fragment and url.isascii() and url.isprintable()
                and chr(92) not in url and " " not in url)

    renders = data.get("renders",{})
    if not isinstance(renders,dict) or len(renders)>200:
        raise ValueError("Use up to 200 rendered pages")
    size = 0
    for url, capture in renders.items():
        if (not permitted(url) or not isinstance(capture,dict)
                or not re.fullmatch("[0-9a-f]{64}",capture["html_sha256"])
                or not isinstance(capture["dom"],str) or not capture["dom"].strip()):
            raise ValueError("Invalid render scope")
        size += len(capture["dom"].encode())
        if size > 32000000:
            raise ValueError("Render batch exceeds 32 MB")
    seeds=data["seeds"]
    if not isinstance(seeds,list) or not 1<=len(seeds)<=5000 or not all(map(permitted,seeds)):
        raise ValueError("Invalid seed")
    sitemap=set()
    if "sitemap" in data:
        plan=watch_plan(dict(sitemap=data["sitemap"],commit=data["commit"],published_at=data["published_at"]))
        sitemap={p["url"] for b in plan["batches"] for p in b["pages"]}
        if not all(map(permitted,sitemap)):
            raise ValueError("Unexpected sitemap host")
    import time
    run = data.get("run_id")
    now = int(time.time())
    attempts = {}
    until = None
    if run is not None:
        import sqlite3
        from contextlib import closing
        from pathlib import Path
        state = Path(os.environ["SERPWEFT_CRAWL_DB"])
        if not state.is_absolute() or state.is_symlink() or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", run):
            raise ValueError("Invalid crawl checkpoint")
        with closing(sqlite3.connect(state)) as db, db:
            os.chmod(state, 0o600)
            db.execute("CREATE TABLE IF NOT EXISTS cooldown(host TEXT PRIMARY KEY, until INTEGER)")
            pause = db.execute("SELECT until FROM cooldown WHERE host=?", (host,)).fetchone()
            if pause and pause[0] > now:
                return dict(requests=0, stop="backoff", deferred_until=pause[0], pending=None,
                            pages={}, links={}, frontier=[], incomplete=True, host=host, queue_limit=False, sitemap_unreached=sorted(sitemap))
    code,policy_headers,body=request("https://"+host+"/robots.txt")
    if code not in (200,404):
        if run is not None:
            with closing(sqlite3.connect(state)) as db, db:
                db.execute("INSERT OR REPLACE INTO cooldown VALUES(?,?)",
                           (host, _retry_deadline(policy_headers, int(time.time()))))
        raise ValueError("Robots policy unavailable")
    rules=parse_rules(body if code==200 else "", "serpweft")
    queue=deque()
    queued=set()
    pages={}
    groups=defaultdict(list)
    links={}
    requests=1
    stopped=None
    overflow = False
    def enqueue(url, level, chain):
        nonlocal overflow
        if url not in queued and len(queued) >= 100000:
            overflow = True
        elif url not in queued:
            queued.add(url)
            queue.append((url,level,chain))
    for seed in seeds:
        enqueue(normalize_url(seed),0,())
    include_sitemap = data.get("seed_sitemap",False)
    if type(include_sitemap) is not bool:
        raise ValueError("Expected boolean seed_sitemap")
    if include_sitemap:
        for url in sorted(sitemap):
            enqueue(normalize_url(url),0,())
    # Single-writer local checkpoint for a bounded, named crawl.
    if run is not None:
        scope_fields = [host, seeds, depth, data.get("pagination"), sorted(sitemap)]
        if renders:
            scope_fields.append(hashlib.sha256(json.dumps(renders,sort_keys=True).encode()).hexdigest())
        if include_sitemap:
            scope_fields.append("seed_sitemap")
        if limit != 2000:
            scope_fields.append(limit)
        scope = hashlib.sha256(json.dumps(scope_fields).encode()).hexdigest()
        with closing(sqlite3.connect(state)) as db, db:
            os.chmod(state, 0o600)
            db.execute("CREATE TABLE IF NOT EXISTS scans(id TEXT PRIMARY KEY, scope TEXT, payload TEXT)")
            stored = db.execute("SELECT scope,payload FROM scans WHERE id=?", (run,)).fetchone()
        if stored:
            if stored[0] != scope:
                raise ValueError("Crawl scope changed")
            pages, links, pending, *extra = json.loads(stored[1])
            attempts = extra[0] if extra else {}
            overflow = extra[1] if len(extra)>1 else len(pages)+len(pending)>=100000
            del stored
            if any(not permitted(u) for u, _, _ in pending):
                raise ValueError("Unexpected checkpoint destination")
            queue = deque((u, level, tuple(chain)) for u, level, chain in pending)
            queued = set(pages) | {item[0] for item in queue}
            for url, existing in pages.items():
                dest = existing.get("canonical")
                if dest and permitted(dest):
                    groups[dest].append(url)
    interval_pages = data.get("checkpoint_every", 50)
    if type(interval_pages) != int or not 1 <= interval_pages <= 500:
        raise ValueError("Invalid checkpoint interval")
    def persist(saved, pending):
        with closing(sqlite3.connect(state)) as db, db:
            if until:
                db.execute("INSERT OR REPLACE INTO cooldown VALUES(?,?)", (host, until))
            db.execute("INSERT OR REPLACE INTO scans VALUES(?,?,?)",
                       (run, scope, json.dumps([saved, links, pending, attempts, overflow], separators=(",", ":"))))
    while queue and requests<budget:
        if run is not None and requests > 1 and (requests-1) % interval_pages == 0:
            persist(pages, list(queue))
        url,level,chain=queue.popleft()
        row=pages[url]=dict(depth=level)
        parts = urlsplit(url)
        if _robots_disallowed(rules, parts.path + ("?" + parts.query if parts.query else "")):
            row["state"]="disallowed"
            continue
        sleep(interval/1000)
        requests+=1
        try:
            status,headers,body=request(url)
            row["status"]=status
            if status in (401,403,429) or status>=500:
                until = _retry_deadline(headers, int(time.time()))
                stopped=row["state"]="backoff"
                break
            if status in (301,302,303,307,308):
                if not headers.get("Location","").strip():
                    row["state"]="redirect_missing_location"
                    continue
                target=urljoin(url,headers.get("Location",""))
                row["state"]="redirect_out_of_scope"
                if permitted(target):
                    target=normalize_url(target)
                    row["redirect"]=target
                    if target in (*chain,url):
                        row["state"]="redirect_loop"
                    elif len(chain)>=3:
                        row["state"]="redirect_limit"
                    else:
                        row["state"]="redirect"
                        enqueue(target,level,(*chain,url))
                continue
            if status!=200 or headers.get_content_type()!="text/html":
                row["state"]="http_error" if status>=400 else "not_html"
                continue
            doc=inspect_markup(url,body,True,full_metadata=True)[0]
            meta=doc["metadata"]
            if suspected_screen(" ".join(meta["titles"]).casefold(),body):
                stopped=row["state"]="interstitial"
                break
            meta["url"] = normalize_url(url)
            codes, canonical = _http_evidence(doc, headers)
            row.update(state="observed", codes=sorted(codes), canonical=canonical,
                       html_sha256=hashlib.sha256(body.encode()).hexdigest(),
                       alternates=meta["alternates"], title=(meta["titles"] or [""])[0][:512])
            if canonical and permitted(canonical):
                groups[canonical].append(url)
            targets={u for u in meta["links"] if permitted(u)}
            if renderer is not None:
                captures=renderer(url,body,rules)
                row["devices"]={}
                for device,details in captures.items():
                    dom=details.pop("dom")
                    final=inspect_markup(url,dom,True,full_metadata=True)[0]["metadata"]
                    targets.update(u for u in final["links"] if permitted(u))
                    meta["nofollow"]=sorted(set(meta["nofollow"]) | set(final["nofollow"]))
                    row["devices"][device]=details
                row["browser_review"]=any(d["blocked"] or d["changes"] or d["layout"]["overflow"]
                                         or any(c!="passed" for c in d.get("checks",[]))
                                          for d in row["devices"].values())
            if url in renders:
                capture = renders[url]
                if capture["html_sha256"] != row["html_sha256"]:
                    row["render_state"]="source_changed"
                else:
                    from gsc_capture import compare_first_html_vs_dom
                    dom = capture["dom"]
                    diff = compare_first_html_vs_dom(url, body, dom)
                    final = inspect_markup(url,dom,True,full_metadata=True)[0]["metadata"]
                    added = {u for u in final["links"] if permitted(u)} - targets
                    row.update(render_state="matched",render_changes=diff["changed_fields"],
                               render_added=sorted(added)[:limit],render_added_count=len(added))
                    meta["nofollow"] = sorted(set(meta["nofollow"]) | set(final["nofollow"]))
                    targets.update(added)
            targets=sorted(targets)
            if len(targets)>limit:
                row["omitted_links"] = len(targets)-limit
                row["truncated"]=True
                targets.sort(key=set(meta["nofollow"]).__contains__)
            links[url]=targets[:limit]
            row["nofollow"] = sorted(set(links[url]).intersection(meta["nofollow"]))
            if level<depth:
                excluded=set(meta["nofollow"])
                for target in links[url]:
                    if target not in excluded:
                        enqueue(target,level+1,())
        except (OSError, ValueError, http.client.HTTPException):
            row["state"]="unobserved"
    if run is not None:
        pending = list(queue)
        saved = pages.copy()
        if stopped:
            attempts[url] = attempts.get(url, 0) + 1
            if stopped == "backoff" and status >= 500 and attempts[url] < 3:
                pending.append((url, level, chain))
                saved.pop(url, None)
            elif status == 429 and attempts[url] < 3:
                pending.insert(0, (url, level, chain))
                saved.pop(url, None)
            else:
                row["quarantine_reason"] = stopped
                row["state"] = "quarantined"
            queue = deque(pending)
        persist(saved, pending)
    # Queue deduplication can hide cycles when both ends were discovered first.
    terminal = {}
    for start in pages:
        if "redirect" not in pages[start]:
            continue
        trail = {}
        node = start
        while node in pages and "redirect" in pages[node] and node not in terminal:
            if node in trail:
                for member in list(trail)[trail[node]:]:
                    pages[member]["state"] = "redirect_loop"
                node = None
                break
            trail[node] = len(trail)
            node = pages[node]["redirect"]
        end = terminal.get(node, node)
        for member in trail:
            terminal[member] = end
            pages[member]["final_url"] = end
    broken = [(src, dst) for src, targets in links.items() for dst in targets
              if pages.get(terminal.get(dst, dst), {}).get("status") in (404, 410)]
    from collections import Counter
    inbound = Counter(dst for src, targets in links.items() for dst in set(targets) if src != dst)
    followed = Counter()
    for src, targets in links.items():
        excluded = set(pages[src].get("nofollow", []))
        followed.update({terminal.get(dst, dst) for dst in targets if dst not in excluded
                         and terminal.get(dst, dst) not in (None, src)})
    titles = defaultdict(list)
    for url, row in pages.items():
        row["followed_inbound"] = followed[url]
        row["inbound"] = inbound[url]
        if row["state"] != "observed":
            continue
        if row["title"]:
            titles[" ".join(row["title"].casefold().split())].append(url)
        target = pages.get(row["canonical"])
        codes = set(row["codes"])
        if row["canonical"] and (not target or target["state"] in (
                "disallowed", "unobserved", "quarantined", "backoff", "interstitial")):
            codes.add("canonical_target_unverified")
        elif target and (target.get("status") != 200 or "noindex" in target.get("codes", [])):
            codes.add("canonical_target_not_indexable")
        elif target and target.get("canonical") and target["canonical"] != row["canonical"]:
            codes.add("canonical_chain")
        for other in row["alternates"].values():
            peer = pages.get(other, {})
            if peer.get("state") == "observed" and url not in peer["alternates"].values():
                codes.add("hreflang_missing_return")
        row["codes"] = sorted(codes)
    unverified = sorted(u for u in renders if pages.get(u,{}).get("render_state")!="matched")
    return dict(render_unverified=unverified, requests=requests, stop=stopped, pending=len(queue), pages=pages, links=links,
                frontier=[item[0] for item in queue], deferred_until=until, attempts=attempts,
                incomplete=bool(unverified or queue or stopped or overflow or any(
                    r.get("truncated") or r["state"] in ("quarantined","unobserved") for r in pages.values())),
                failed_links=[(src, dst) for src, targets in links.items() for dst in targets
                              if terminal.get(dst, dst) is None
                              or pages.get(terminal.get(dst, dst), {}).get("status", 0) >= 500],
                duplicate_titles=[group for group in titles.values() if len(group) > 1],
                queue_limit=overflow, broken=broken,
                canonical_groups={u:v for u,v in groups.items() if len(v)>1},
                sitemap_unreached=sorted(sitemap-pages.keys()),
                sitemap_only=sorted(sitemap - set(seeds) - {v for values in links.values() for v in values}),
                host=host)

def provider_check(data):
    """Check saved responses without exposing targets or raw rows."""
    import hashlib
    import json

    cutoff = datetime.fromisoformat(data["as_of"])
    hours = data["max_age_hours"]
    rows = data["responses"]
    if (cutoff.tzinfo is None or type(hours) is not int or not 1 <= hours <= 8760
            or not isinstance(rows, list) or not 1 <= len(rows) <= 1000):
        raise ValueError("Invalid provider batch")
    checks = []
    seen = set()
    for row in rows:
        item = {"status": "invalid"}
        try:
            obs = normalize_provider(row)
            age = (cutoff - datetime.fromisoformat(obs["fetched_at"])).total_seconds()
            digest = hashlib.sha256(json.dumps(obs, sort_keys=True, allow_nan=False).encode()).hexdigest()
            status = obs["status"]
            if digest in seen:
                status = "duplicate"
            elif age < 0:
                status = "future"
            elif age > hours * 3600:
                status = "stale"
            seen.add(digest)
            item.update(provider=obs["provider"], status=status, sha256=digest,
                        metrics=sorted({m["metric"] for m in obs["metrics"]}),
                        fetched_at=obs["fetched_at"], reported_cost_usd=obs["reported_cost_usd"])
        except (AttributeError, KeyError, ValueError, TypeError, IndexError, OverflowError):
            pass
        checks.append(item)
    return dict(checks=checks, requests=0, blocking=sum(c["status"] != "observed" for c in checks))

def pulse(data, *, now=None):
    """One scheduler writer per database. Commit observations before sending counts."""
    import sqlite3
    import time
    from contextlib import closing
    stamp = int(time.time()) if now is None else now
    result = _pulse_tick(data, now=stamp)
    host = data["host"]
    prefix = "https://" + host + "/%"
    with closing(sqlite3.connect(os.environ["SERPWEFT_PULSE_DB"])) as db, db:
        counts = db.execute("SELECT event, count(*) FROM events WHERE ts>? AND ts<=? AND url LIKE ? GROUP BY event",
                            (stamp-604800, stamp, prefix))
        result["week"] = dict({"opened":0, "resolved":0}, **dict(counts))
        if os.getenv("SERPWEFT_PULSE_NOTIFY") == "1":
            if not os.getenv("SERPWEFT_NOTIFY"):
                raise ValueError("Select a delivery channel")
            previous = db.execute("SELECT cursor FROM deliveries WHERE host=?", (host,)).fetchone()
            rows = db.execute("SELECT rowid,event FROM events WHERE rowid>? AND url LIKE ? ORDER BY rowid LIMIT 1000",
                              (previous[0] if previous else 0, prefix)).fetchall()
            if rows:
                opened = sum(item[1] == "opened" for item in rows)
                notify_counts(dict(new_alerts=range(opened), resolved=range(len(rows)-opened)))
                db.execute("INSERT OR REPLACE INTO deliveries VALUES(?,?)", (host, rows[-1][0]))
            result["delivered"] = len(rows)
    return result


def _pulse_tick(data, *, now=None):
    """One bounded scheduler tick. Keep retry deadlines and open incidents across runs."""
    import sqlite3
    import time
    from contextlib import closing
    from email.utils import parsedate_to_datetime
    from pathlib import Path
    from gsc_deployment import parse_rules, _robots_disallowed

    host, rows = data["host"], data["pages"]
    state = Path(os.environ["SERPWEFT_PULSE_DB"])
    interval = data.get("interval_seconds", 3600)
    budget = data.get("budget", 5)
    if (data.get("authorized") is not True or host not in os.getenv("SERPWEFT_WATCH_HOSTS","").split(",")
            or not re.fullmatch("[a-z0-9.-]+", host) or not state.is_absolute() or state.is_symlink()
            or not isinstance(rows,list) or not 1 <= len(rows) <= 5000
            or type(interval) is not int or not 60 <= interval <= 604800
            or type(budget) is not int or not 2 <= budget <= 20):
        raise ValueError("Invalid monitoring scope")
    jobs = {}
    for row in rows:
        url = row["url"]
        parts = urlsplit(url)
        if (parts.scheme != "https" or parts.netloc != host or not parts.path or parts.query or parts.fragment
                or not url.isascii() or not url.isprintable() or chr(92) in url or " " in url
                or type(row["indexable"]) is not bool or "canonical" not in row or row.get("max_redirects")
                or url in jobs or type(row.get("priority",0)) is not int):
            raise ValueError("Invalid monitored page")
        jobs[url] = hashlib.sha256(json.dumps({k:v for k,v in row.items() if k!="priority"},
                                              sort_keys=True).encode()).hexdigest()
    timestamp = int(time.time() if now is None else now)
    report = dict(requests=0, events=[], retries=[], checked=[], deferred_until=None, blocked=[], new_alerts=0)
    def defer(headers):
        value = headers.get("Retry-After","")
        try:
            return max(timestamp + 60, timestamp + int(value) if value.isdecimal()
                       else int(parsedate_to_datetime(value).timestamp()))
        except (ValueError, TypeError, OverflowError, OSError):
            return timestamp + 900

    with closing(sqlite3.connect(state)) as db, db:
        os.chmod(state, 0o600)
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS jobs(url TEXT PRIMARY KEY, fingerprint TEXT, due INTEGER, etag TEXT, issues TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS pauses(host TEXT PRIMARY KEY, until INTEGER)")
        db.execute("CREATE TABLE IF NOT EXISTS events(ts INTEGER, url TEXT, event TEXT, issue TEXT)")
        db.execute("CREATE INDEX IF NOT EXISTS recent_events ON events(ts)")
        db.execute("CREATE INDEX IF NOT EXISTS page_events ON events(url,ts)")
        db.execute("CREATE TABLE IF NOT EXISTS revisions(url TEXT, ts INTEGER, fields TEXT, PRIMARY KEY(url, ts))")
        db.execute("CREATE TABLE IF NOT EXISTS deliveries(host TEXT PRIMARY KEY, cursor INTEGER)")
        paused = db.execute("SELECT until FROM pauses WHERE host=?", (host,)).fetchone()
        due = []
        for row in rows:
            url = row["url"]
            saved = db.execute("SELECT fingerprint,due,etag,issues FROM jobs WHERE url=?", (url,)).fetchone()
            if not saved or saved[0]!=jobs[url]:
                saved = (jobs[url],0,None,saved[3] if saved else "[]")
            if saved[1] <= timestamp:
                due.append((saved[1], -row.get("priority",0), url, row, saved))
        report["pending"] = len(due)
        if paused and paused[0] > timestamp:
            report["deferred_until"] = paused[0]
            return report
        if not due:
            return report

        def pause(headers):
            until = defer(headers)
            db.execute("INSERT OR REPLACE INTO pauses VALUES(?,?)",(host,until))
            report["deferred_until"] = until

        def fetch(url, headers):
            report["requests"] += 1
            try:
                return request(url,headers=headers)
            except (OSError,ValueError,http.client.HTTPException):
                return 0, {}, ""

        def retry(url, saved, reason, headers):
            until = defer(headers)
            db.execute("INSERT OR REPLACE INTO jobs VALUES(?,?,?,?,?)",
                       (url, jobs[url], until, saved[2], saved[3]))
            report["retries"].append(dict(url=url, reason=reason, due=until))
            report["pending"] -= 1

        status, headers, body = fetch("https://"+host+"/robots.txt", {})
        if status not in (200,404):
            pause(headers)
            return report
        rules = parse_rules(body if status==200 else "", "serpweft")
        for _, _, url, row, saved in sorted(due):
            if report["requests"] >= budget:
                break
            if _robots_disallowed(rules,urlsplit(url).path):
                report["blocked"].append(url)
                continue
            time.sleep(1)
            status, headers, body = fetch(url, {"If-None-Match":saved[2]} if saved[2] else {})
            old = set(json.loads(saved[3]))
            if status==304 and saved[2]:
                current, tag = old, saved[2]
            elif status in (0, 304):
                retry(url, saved, "transport" if not status else "unexpected_304", headers)
                continue
            elif status in (401,403,429) or status>=500:
                pause(headers)
                break
            else:
                snapshot = {"status":status}
                current = set(observe(row,fetch=lambda _: (status,headers,body),snapshot=snapshot))
                if "unobserved" in current or (status==200 and headers.get_content_type()!="text/html"):
                    retry(url, saved, "unsupported_content" if status == 200 else "unobserved", headers)
                    continue
                tag = headers.get("ETag") if status==200 else None
            for event, changes in (("opened",current-old), ("resolved",old-current)):
                for issue in sorted(changes):
                    db.execute("INSERT INTO events VALUES(?,?,?,?)",(timestamp,url,event,issue))
                    report["events"].append(dict(url=url,event=event,issue=issue,ts=timestamp))
                    report["new_alerts"] += int(event=="opened")
            db.execute("INSERT OR REPLACE INTO jobs VALUES(?,?,?,?,?)",
                       (url,jobs[url],timestamp+interval,tag,json.dumps(sorted(current))))
            history = db.execute("SELECT ts, fields FROM revisions WHERE url=? ORDER BY ts DESC LIMIT 30",
                                 (url,)).fetchall()
            changed = []
            if status != 304:
                fields = {k:hashlib.sha256(json.dumps(v,sort_keys=True).encode()).hexdigest()
                          for k,v in snapshot.items()}
                old_fields = json.loads(history[0][1]) if history else {}
                if history:
                    changed = sorted(k for k in fields.keys() | old_fields.keys()
                                     if fields.get(k)!=old_fields.get(k))
                if changed or not history:
                    db.execute("INSERT OR REPLACE INTO revisions VALUES(?,?,?)",(url,timestamp,json.dumps(fields)))
                    db.execute("DELETE FROM revisions WHERE url=? AND ts NOT IN "
                               "(SELECT ts FROM revisions WHERE url=? ORDER BY ts DESC LIMIT 30)",(url,url))
                    history.insert(0,(timestamp,json.dumps(fields)))
            priority = _incident_priority(current)
            report["checked"].append(dict(url=url,status=status,issues=sorted(current),changed=changed,
                                          priority=priority,
                                          revisions=[t for t,_ in history[:30]]))
            report["pending"] -= 1
    return report

def edge_csv(report):
    """All recorded edges, without a dashboard preview limit."""
    import csv
    import io
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(("source", "target"))
    for source, targets in report["links"].items():
        for target in targets:
            if not all(u.startswith("https://") for u in (source, target)):
                raise ValueError("Unexpected crawl edge")
            writer.writerow((source, target))
    return stream.getvalue()

def geo_sample(data):
    from gsc_visibility import geo_track, geo_import

    day = datetime.now(timezone.utc).date().isoformat()
    prompt = data["prompt"]
    provider = data.get("provider","openai")
    if (provider not in ("openai","gemini","anthropic","perplexity") or not isinstance(data.get("model"),str)
            or ("start" in data)!=("end" in data)):
        raise ValueError("Check provider, model and date pair")
    prefix = {"openai":"gpt-", "gemini":"gemini-", "anthropic":"claude-", "perplexity":"sonar"}[provider]
    cost, limit = data["estimated_cents"], data["budget_cents"]
    if (
        not isinstance(prompt, str)
        or not prompt.strip()
        or len(prompt) > 2000
        or type(cost) is not int
        or type(limit) is not int
        or not 0 < cost <= limit
        or not re.fullmatch(prefix+(r"(?:-pro)?" if provider=="perplexity" else r"[a-zA-Z0-9.-]{1,60}"), data["model"])
    ):
        raise ValueError("Invalid prompt, model or cost")
    row = dict(
        source=provider+"-api",
        device="api",
        **{k: data[k] for k in ("locale", "topic", "prompt_id", "model")},
    )
    panel = dict(
        authorized=data["authorized"],
        domain=data["domain"],
        brand=data["brand"],
        brand_aliases=data.get("brand_aliases",[]),
        competitors=data["competitors"],
        schedule=[row],
        dates=[day],
        observations=[],
    )
    geo_track(panel)
    endpoint = "https://api.openai.com/v1/responses"
    body = dict(
        model=row["model"],
        input=prompt,
        instructions="Answer in " + row["locale"],
        tools=[dict(type="web_search")],
        tool_choice="required",
        store=False,
        max_output_tokens=1500,
        max_tool_calls=1,
    )
    if provider in ("anthropic","perplexity"):
        messages=[dict(role="user",content="Answer in "+row["locale"]+"\n"+prompt)]
        body=dict(model=row["model"],messages=messages,max_tokens=1500)
        if provider=="anthropic":
            endpoint="https://api.anthropic.com/v1/messages"
            body["tools"]=[dict(type="web_search_20250305",name="web_search",max_uses=1)]
        else:
            endpoint="https://api.perplexity.ai/chat/completions"
    if provider=="gemini":
        endpoint="https://generativelanguage.googleapis.com/v1beta/interactions"
        body=dict(model=row["model"],input="Answer in "+row["locale"]+"\n"+prompt,
                  tools=[dict(type="google_search")],store=False)
    plan = dict(
        endpoint=endpoint,
        panel=panel,
        body=body,
        estimated_cents=cost,
        budget_cents=limit,
    )
    schedule = None
    if "start" in data or "end" in data:
        from datetime import date

        start, end = date.fromisoformat(data["start"]), date.fromisoformat(data["end"])
        if not 0 <= (end - start).days < 31:
            raise ValueError("Schedule up to 31 days")
        plan.update(start=start.isoformat(), end=end.isoformat())
        fixed = dict(plan, panel=dict(panel, dates=[]))
        schedule = hashlib.sha256(
            json.dumps(fixed, sort_keys=True).encode()
        ).hexdigest()
    if data.get("execute") is not True:
        if schedule:
            return dict(plan, schedule_sha256=schedule, requests=0)
        return _preview(plan)
    key = _credential(provider)
    receipt = _reserve(plan, schedule=schedule)
    try:
        headers = ({"x-goog-api-key":key,"Api-Revision":"2026-05-20"} if provider=="gemini"
                   else {"Authorization":"Bearer "+key})
        if provider=="anthropic":
            headers={"x-api-key":key,"anthropic-version":"2026-10-21"}
        status, _, text = request(endpoint,body,headers)
        if status != 200 or key in text:
            raise ValueError
        response = json.loads(text)
        if provider=="anthropic":
            if response["stop_reason"]!="end_turn":
                raise ValueError("Incomplete answer")
            parts=[dict(text=p["text"],annotations=[
                dict(type="url_citation",url=c["url"]) for c in p.get("citations",[])
                if c["type"]=="web_search_result_location"])
                for p in response["content"] if p["type"]=="text"]
        elif provider=="perplexity":
            choice=response["choices"][0]
            if choice["finish_reason"]!="stop":
                raise ValueError("Incomplete answer")
            parts=[dict(text=choice["message"]["content"],annotations=[
                dict(type="url_citation",url=url) for url in response["citations"]])]
        elif provider=="gemini":
            steps=response["steps"]
            if response["status"]!="completed" or not any(step["type"]=="google_search_result" for step in steps):
                raise ValueError
            parts=[p for step in steps if step["type"]=="model_output" for p in step["content"]
                   if p["type"]=="text"]
        else:
            output = response["output"]
            if response["status"] != "completed" or not any(
                i["type"] == "web_search_call" and i["status"] == "completed"
                for i in output
            ):
                raise ValueError
            parts = [
                p
                for i in output
                if i["type"] == "message"
                for p in i["content"]
                if p["type"] == "output_text"
            ]
        links = sorted(
            {
                a["url"].split("#", 1)[0]
                for p in parts
                for a in p.get("annotations",[])
                if a["type"] == "url_citation"
            }
        )
        if provider in ("anthropic","perplexity") and not links:
            raise ValueError("Unverified grounding")
        sample = dict(
            row,
            date=day,
            answer=" ".join(p["text"] for p in parts),
            citations=links,
            prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
            response_sha256=hashlib.sha256(text.encode()).hexdigest(),
        )
        result = geo_import(panel, [dict(panel, observations=[sample])])
        return dict(result, requests=1, budget=receipt)
    except (
        ValueError,
        KeyError,
        OSError,
        TypeError,
        IndexError,
        AttributeError,
        http.client.HTTPException,
    ):
        raise ValueError(
            "Unusable sample. Check reservation before retrying."
        ) from None

def _incident_priority(issues):
    if any(code == "index_intent" or code.startswith("http_") for code in issues):
        return "P0"
    if any("canonical" in code or "hreflang" in code for code in issues):
        return "P1"
    return "P2" if issues else None


def pulse_history(data):
    import sqlite3
    from pathlib import Path
    from contextlib import closing
    from collections import Counter

    url = data["url"]
    u = urlsplit(url)
    path = Path(os.environ["SERPWEFT_PULSE_DB"])
    if (
        data.get("authorized") is not True
        or u.scheme != "https"
        or not u.hostname
        or u.hostname != u.netloc
        or u.query
        or u.fragment
        or not u.path
        or u.hostname not in os.getenv("SERPWEFT_WATCH_HOSTS", "").split(",")
        or not path.is_absolute()
        or path.is_symlink()
        or not path.is_file()
    ):
        raise ValueError("Select one monitored public URL and its private database")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        current = db.execute(
            "SELECT issues,due FROM jobs WHERE url=?", (url,)
        ).fetchone()
        if not current:
            raise ValueError("No history for URL")
        events = db.execute(
            "SELECT ts,event,issue FROM events WHERE url=? ORDER BY ts DESC,rowid DESC LIMIT 101",
            (url,),
        ).fetchall()
        snapshots = db.execute(
            "SELECT ts,fields FROM revisions WHERE url=? ORDER BY ts DESC LIMIT 30",
            (url,),
        ).fetchall()
    changes = []
    previous = None
    for ts, raw in reversed(snapshots):
        fields = json.loads(raw)
        delta = (
            None
            if previous is None
            else sorted(
                k
                for k in previous.keys() | fields.keys()
                if fields.get(k) != previous.get(k)
            )
        )
        changes.append(dict(timestamp=ts, changed=delta))
        previous = fields
    issues = json.loads(current[0])
    counts = Counter(issue for _, event, issue in events[:100] if event == "opened")
    return dict(
        url=url,
        requests=0,
        open_issues=issues,
        priority=_incident_priority(issues),
        next_due=current[1],
        revisions=changes,
        events_truncated=len(events) > 100,
        repeated=sorted(code for code, n in counts.items() if n >= 2),
        events=[dict(timestamp=t, event=e, issue=i) for t, e, i in events[:100]],
    )

def crawl_diff(data):
    """Plan a bounded follow-up without treating uncovered pages as deleted."""
    left, right = data["before"], data["after"]
    if not left["host"] or left["host"] != right["host"]:
        raise ValueError("Compare a single host")
    rows = []
    for url in sorted(left["pages"].keys() | right["pages"].keys()):
        if not url.startswith("https://" + left["host"] + "/"):
            raise ValueError("Unexpected host")
        a, b = left["pages"].get(url), right["pages"].get(url)
        if not b or b["state"] not in ("observed","http_error","redirect"):
            status = "unverified"
        elif b.get("status") in (404,410):
            status = "missing"
        elif not a:
            status = "new"
        elif any(a.get(k)!=b.get(k) for k in ("codes","title","canonical","redirect","status","state")):
            status = "seo_changed"
        elif a.get("html_sha256")!=b.get("html_sha256"):
            status = "body_changed"
        else:
            continue
        rows.append(dict(url=url,status=status,links=(a or b).get("followed_inbound",0)))
    order = ["missing","seo_changed","unverified","new","body_changed"]
    rows.sort(key=lambda r:(order.index(r["status"]),-r["links"]))
    return dict(host=left["host"],rows=rows,requests=0,
                partial=any(d.get("incomplete") is not False for d in (left,right)),
                seeds=[r["url"] for r in rows[:5000]],remaining=max(0,len(rows)-5000))
