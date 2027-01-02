"""Authorized Chromium replay of HTTPS crawl responses. No direct browser network."""

from urllib.parse import urlsplit
import http.client
import re


def _asset(origin, url, kind):
    u = urlsplit(url)
    return (
        kind in ("script", "stylesheet")
        and url.startswith(origin + "/")
        and not u.query
        and not u.fragment
        and ".." not in u.path.split("/")
        and re.fullmatch(r"/[a-zA-Z0-9_./-]+\.(?:m?js|css)", u.path) is not None
    )


def browser_crawl(data):
    from gsc_live import crawl, request
    from gsc_capture import _read_dom_html, compare_first_html_vs_dom
    from gsc_deployment import _robots_disallowed
    from time import sleep

    extra = data.get("asset_budget", 10)
    settle = data.get("settle_ms", 2000)
    if (
        data.get("authorized") is not True
        or data.get("execute_scripts") is not True
        or type(extra) != int
        or not 0 <= extra <= 60
        or type(settle) != int
        or not 500 <= settle <= 20000
        or data.get("budget", 100) > 50
        or "renders" in data
        or "run_id" in data
    ):
        raise ValueError("Review browser scope and budgets")
    origin = "https://" + data["host"]
    probes = data.get("probes", {})
    if (
        not isinstance(probes, dict)
        or not set(probes) <= set(data["seeds"])
        or len(probes) > 10
    ):
        raise ValueError("Only probe declared seeds")
    for items in probes.values():
        if not isinstance(items, list) or not 1 <= len(items) <= 5:
            raise ValueError("Use up to five checks per seed")
        for item in items:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("expect"), str)
                or not 1 <= len(item["expect"].strip()) <= 200
            ):
                raise ValueError("Expected visible text")
            if set(item) != {"expect"} and (
                set(item) != {"id", "number", "expect"}
                or not re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,79}", item["id"])
                or not re.fullmatch("[0-9][0-9.,]{0,20}", item["number"])
            ):
                raise ValueError("Only bounded numeric examples")
    try:
        from playwright.sync_api import sync_playwright, Error
    except ImportError as exc:
        raise ValueError("Install Playwright and Chrome") from exc
    cache = {}
    stopped = False
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", chromium_sandbox=True)

            def render(url, html, rules):
                nonlocal stopped
                captures = {}
                for device, width in (("desktop", 1440), ("mobile", 390)):
                    ctx = browser.new_context(
                        offline=True,
                        service_workers="block",
                        viewport={"width": width, "height": 900},
                        is_mobile=device == "mobile",
                        has_touch=device == "mobile",
                    )
                    blocked = set()

                    def route(r):
                        nonlocal stopped
                        q = r.request
                        if (
                            q.method == "GET"
                            and q.url == url
                            and q.resource_type == "document"
                            and not q.redirected_from
                        ):
                            return r.fulfill(
                                body=html.encode(),
                                content_type="text/html; charset=utf-8",
                            )
                        if (
                            q.method == "GET"
                            and _asset(origin, q.url, q.resource_type)
                            and not _robots_disallowed(rules, urlsplit(q.url).path)
                        ):
                            if (
                                q.url not in cache
                                and len(cache) < extra
                                and not stopped
                            ):
                                cache[q.url] = None
                                sleep(data.get("delay_ms", 1000) / 1000)
                                try:
                                    status, h, body = request(q.url)
                                    mime = h.get_content_type()
                                    if (
                                        status == 200
                                        and mime
                                        in (
                                            "application/javascript",
                                            "text/javascript",
                                            "text/css",
                                        )
                                        and len(body.encode()) <= 2_000_000
                                    ):
                                        cache[q.url] = (mime, body)
                                    elif status in (401, 403, 429) or status >= 500:
                                        stopped = True
                                except (OSError, ValueError, http.client.HTTPException):
                                    stopped = True
                            if cache.get(q.url):
                                mime, body = cache[q.url]
                                return r.fulfill(
                                    body=body.encode(),
                                    content_type=mime + "; charset=utf-8",
                                )
                        if q.resource_type in (
                            "xhr",
                            "fetch",
                            "script",
                            "stylesheet",
                            "document",
                        ):
                            blocked.add(q.resource_type)
                        return r.abort()

                    try:
                        ctx.route("**/*", route)
                        page = ctx.new_page()
                        page.goto(url, wait_until="domcontentloaded", timeout=90000)
                        page.wait_for_timeout(settle)
                        page.evaluate(
                            "window.scrollTo(0,document.documentElement.scrollHeight)"
                        )
                        page.wait_for_timeout(450)
                        if page.url != url:
                            raise ValueError("Unexpected navigation")
                        dom, err = _read_dom_html(page, 8000000)
                        if err:
                            raise ValueError("Missing DOM")
                        delta = compare_first_html_vs_dom(url, html, dom)
                        layout = page.evaluate("""()=>({overflow: document.documentElement.scrollWidth>innerWidth,
                          heading_y:document.querySelector('h1')?Math.round(document.querySelector('h1').getBoundingClientRect().top+scrollY):null,
                          words:(document.querySelector('main')||document.body).innerText.split(/\\s+/).length})""")
                        checks = []
                        for step in probes.get(url, []):
                            if "number" in step:
                                field = page.locator("#" + step["id"])
                                if (
                                    field.count() != 1
                                    or not field.is_visible()
                                    or not field.evaluate("""el=>el.tagName==='INPUT' && !el.form &&
                                      ['number','text','tel'].includes(el.type)""")
                                ):
                                    checks.append("unavailable")
                                    continue
                                try:
                                    field.fill(step["number"], timeout=1500)
                                except Error:
                                    checks.append("unavailable")
                                    continue
                            try:
                                page.wait_for_function(
                                    "s=>document.body.innerText.includes(s)",
                                    arg=step["expect"],
                                    timeout=1800,
                                )
                                checks.append("passed")
                            except Error:
                                checks.append(
                                    "unverified" if blocked else "not_visible"
                                )
                        captures[device] = dict(
                            checks=checks,
                            dom=dom,
                            blocked=sorted(blocked),
                            changes=delta["changed_fields"],
                            layout=layout,
                        )
                    finally:
                        ctx.close()
                return captures

            report = crawl(data, renderer=render)
            browser.close()
        except Error as exc:
            raise ValueError("Browser unavailable or capture incomplete") from exc
    report["asset_requests"] = len(cache)
    report["asset_stop"] = stopped
    report["blocking"] = int(
        stopped
        or report["incomplete"]
        or any(
            p.get("browser_review")
            or p["state"] in ("http_error", "redirect_loop", "not_html")
            for p in report["pages"].values()
        )
    )
    return report
