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
from urllib.parse import urlsplit

from gsc_page import inspect_markup
from gsc_deployment import _header_noindex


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
                    **({"Content-Type": "application/json"} if payload else {}),
                    **(headers or {}),
                },
            )
            response = conn.getresponse()
            limit = 8_000_000
            data = response.read(limit + 1)
            if len(data) > limit:
                raise ValueError("Response too large")
            return response.status, response.headers, data.decode("utf-8-sig")
        finally:
            conn.close()


def observe(row):
    try:
        status, headers, html = request(row["url"])
        if status != 200:
            return ["http_" + str(status)]
        report, _ = inspect_markup(row["url"], html, True)
        codes = {x["code"] for x in report["findings"]}
        robots = "\n".join(headers.get_all("X-Robots-Tag", []))
        issues = sorted(
            codes
            & {
                "multiple_canonicals",
                "meta_refresh_instant",
                "unavailable_after_expired",
            }
        )
        if ("noindex" in codes or _header_noindex(robots)) == row["indexable"]:
            issues.append("index_intent")
        if report["metadata"]["resolved_canonical"] != row["canonical"]:
            issues.append("canonical")
        if "title" in row and report["metadata"]["titles"] != [row["title"]]:
            issues.append("title")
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
        ):
            raise ValueError("Invalid watch target")
    previous = data.get("previous", {})
    scope = hashlib.sha256(
        json.dumps([revision, data["published_at"], pages], sort_keys=True).encode()
    ).hexdigest()
    if previous and previous["scope"] != scope:
        raise ValueError("Watch scope changed")
    done = previous.get("completed", [])
    missed = previous.get("missed", [])
    due = [m for m in (15, 1440) if age >= 60 * m and m not in done + missed]
    if not due:
        return {
            **previous,
            "scope": scope,
            "requests": 0,
            "new_alerts": [],
            "resolved": [],
            "completed": done,
        }
    incidents = [f"{i}:{code}" for i, row in enumerate(pages) for code in observe(row)]
    prior = set(previous.get("incidents", []))
    return dict(
        scope=scope,
        completed=done + [due[-1]],
        missed=missed + due[:-1],
        requests=len(pages),
        incidents=incidents,
        new_alerts=sorted(set(incidents) - prior),
        resolved=sorted(prior - set(incidents)),
    )
