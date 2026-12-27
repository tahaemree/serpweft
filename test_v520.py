"""Offline tests for optional loopback browser capture and deployment review fixes."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import gsc_capture as cap
import gsc_deployment as dep
from gsc_verify import compare, scan

BASE = "https://example.org/"
ORIGIN = "http://127.0.0.1:4173"


class _FakeRequest:
    def __init__(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        redirected_from: _FakeRequest | None = None,
        response: _FakeResponse | None = None,
        is_navigation: bool = True,
        frame: object | None = None,
    ):
        self.url = url
        self.headers = headers or {}
        self.redirected_from = redirected_from
        self._response = response
        self._is_navigation = is_navigation
        self.frame = frame

    def response(self):
        return self._response

    def is_navigation_request(self):
        return self._is_navigation


class _FakeResponse:
    def __init__(
        self,
        url: str,
        status: int,
        *,
        headers_array: list[dict[str, str]] | None = None,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
        text: str | None = None,
        request: _FakeRequest | None = None,
    ):
        self.url = url
        self.status = status
        self._headers_array = headers_array
        self.headers = headers or {}
        self._body = body
        self._text = text
        self.request = request

    def headers_array(self):
        if self._headers_array is not None:
            return self._headers_array
        return [{"name": k, "value": v} for k, v in self.headers.items()]

    def body(self):
        if self._body is not None:
            return self._body
        if self._text is not None:
            return self._text.encode("utf-8")
        return b""


class _FakeRoute:
    def __init__(self, request: _FakeRequest):
        self.request = request
        self.aborted: str | None = None
        self.continued = False

    def abort(self, error_code: str = "failed"):
        self.aborted = error_code

    def continue_(self):
        self.continued = True


class _FakeTimeoutError(Exception):
    pass


_FakeTimeoutError.__name__ = "TimeoutError"


class _FakePage:
    def __init__(self, handler, main_frame: object):
        self._handler = handler
        self.main_frame = main_frame
        self._listeners: dict[str, list] = {}
        self._dom = ""
        self.closed = False
        self.goto_calls: list[tuple[str, str, int]] = []
        self.screenshot_calls: list[dict] = []

    def on(self, event: str, callback):
        self._listeners.setdefault(event, []).append(callback)

    def emit(self, event: str, payload):
        for callback in self._listeners.get(event, ()):
            callback(payload)

    def goto(self, url: str, wait_until: str = "load", timeout: int = 10000):
        self.goto_calls.append((url, wait_until, timeout))
        result = self._handler(self, url)
        if isinstance(result, Exception):
            raise result
        response, dom = result
        self._dom = dom
        return response

    def content(self) -> str:
        return self._dom

    def screenshot(self, **kwargs):
        self.screenshot_calls.append(kwargs)
        path = Path(kwargs["path"])
        payload = getattr(self, "_screenshot_bytes", b"\x89PNG\r\n\x1a\nfake")
        path.write_bytes(payload)

    def close(self):
        self.closed = True


class _FakeContext:
    def __init__(self, page_handler, kwargs: dict):
        self.kwargs = kwargs
        self._page_handler = page_handler
        self.route_patterns: list[str] = []
        self.route_handler = None
        self.clear_cookies_calls = 0
        self.pages: list[_FakePage] = []
        self.closed = False
        self._main_frame = object()

    def route(self, pattern: str, handler):
        self.route_patterns.append(pattern)
        self.route_handler = handler

    def clear_cookies(self):
        self.clear_cookies_calls += 1

    def new_page(self):
        page = _FakePage(self._page_handler, self._main_frame)
        self.pages.append(page)
        return page

    def close(self):
        self.closed = True


class _FakeBrowser:
    def __init__(self, page_handler, launch_kwargs: dict):
        self.launch_kwargs = launch_kwargs
        self._page_handler = page_handler
        self.contexts: list[_FakeContext] = []
        self.closed = False

    def new_context(self, **kwargs):
        ctx = _FakeContext(self._page_handler, kwargs)
        self.contexts.append(ctx)
        return ctx

    def close(self):
        self.closed = True


class _FakePlaywrightFactory:
    def __init__(self, page_handler):
        self._page_handler = page_handler
        self.browsers: list[_FakeBrowser] = []
        self.chromium = SimpleNamespace(launch=self._launch)

    def _launch(self, **kwargs):
        browser = _FakeBrowser(self._page_handler, kwargs)
        self.browsers.append(browser)
        return browser

    def __call__(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class CaptureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def _make_site(self, **pages):
        folder = self.root / "site"
        folder.mkdir(exist_ok=True)
        for name, html in pages.items():
            target = folder / (name + ".html")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(html, encoding="utf-8")
        return folder, scan(folder, BASE)

    def test_origin_and_path_validation(self):
        for raw, expected in [
            ("http://127.0.0.1:4173", "http://127.0.0.1:4173"),
            ("HTTP://LOCALHOST:3000", "http://localhost:3000"),
            ("http://[::1]:8080", "http://[::1]:8080"),
            ("http://127.0.0.1", "http://127.0.0.1"),
        ]:
            with self.subTest(origin=raw):
                self.assertEqual(cap.validate_origin(raw)[0], expected)

        for bad in [
            "https://127.0.0.1:4173",
            "http://example.com",
            "http://0.0.0.0:4173",
            "http://192.168.1.10:4173",
            "http://2130706433:4173",
            "http://127.1:4173",
            "http://localhost.:4173",
            "http://user:pass@127.0.0.1:4173",
            "http://@127.0.0.1:4173",
            "http://127.0.0.1:4173/",
            "http://127.0.0.1:4173/sub",
            "http://127.0.0.1:4173?a=1",
            "http://127.0.0.1:4173#frag",
            "http://127.0.0.1:0",
            "http://127.0.0.1:99999",
            "http://127.0.0.1:04173",
            "http://127.0.0.1:",
            "file:///etc/passwd",
        ]:
            with self.subTest(bad_origin=bad):
                with self.assertRaises(ValueError):
                    cap.validate_origin(bad)

        for good_path in ["/", "/blog/", "/docs/page.html", "/a-b_c/123"]:
            self.assertEqual(cap.validate_path(good_path), good_path)

        for bad_path in [
            "",
            "relative",
            "//evil.com/",
            "/a/../b",
            "/a/%2e%2e/b",
            "/a\\b",
            "/a?token=1",
            "/a#frag",
            "/a\nb",
            "/a b",
            "/a%0Ab",
            "/a%5Cb",
        ]:
            with self.subTest(bad_path=bad_path):
                with self.assertRaises(ValueError):
                    cap.validate_path(bad_path)

    def test_paths_file_dedupe_and_comments(self):
        paths_file = self.root / "paths.txt"
        paths_file.write_text("# comment\n\n/\n/blog/ # inline\n/\n", encoding="utf-8")
        self.assertEqual(cap._read_paths_file(paths_file, 5), ["/", "/blog/"])

    def test_lazy_playwright_unavailable(self):
        dep_out = self.root / "dep.json"
        diag_out = self.root / "diag.json"
        stderr = io.StringIO()
        with patch.dict(sys.modules, {"playwright": None, "playwright.sync_api": None}):
            with contextlib.redirect_stderr(stderr):
                code = cap.main(
                    [
                        "--origin",
                        ORIGIN,
                        "--path",
                        "/",
                        "--deployment-out",
                        str(dep_out),
                        "--diagnostics-out",
                        str(diag_out),
                    ]
                )
        self.assertEqual(code, 2)
        self.assertIn("Playwright is not installed", stderr.getvalue())
        self.assertFalse(dep_out.exists())

    def test_fresh_context_route_blocking_credentials_and_device_profiles(self):
        def handler(page: _FakePage, url: str):
            req = _FakeRequest(url, frame=page.main_frame)
            resp = _FakeResponse(
                url,
                200,
                headers={"Content-Type": "text/html; charset=utf-8"},
                body=b"<title>Ok</title>",
                request=req,
            )
            return resp, "<title>Ok</title>"

        for device, expected_mobile, expected_viewport in [
            ("desktop", False, {"width": 1280, "height": 720}),
            ("mobile", True, {"width": 390, "height": 844}),
        ]:
            with self.subTest(device=device):
                factory = _FakePlaywrightFactory(handler)
                deployment, diagnostics = cap.capture_pages(
                    ORIGIN,
                    ["/", "/about/"],
                    device=device,
                    playwright_factory=factory,
                )
                self.assertEqual(set(deployment), {"/", "/about/"})
                self.assertEqual(diagnostics["device"], device)
                self.assertEqual(diagnostics["viewport"], expected_viewport)
                browser = factory.browsers[0]
                self.assertEqual(browser.launch_kwargs["headless"], True)
                self.assertIn("--proxy-bypass-list=<-loopback>;http://127.0.0.1:4173", browser.launch_kwargs["args"])
                ctx = browser.contexts[0]
                self.assertEqual(ctx.kwargs["service_workers"], "block")
                self.assertFalse(ctx.kwargs["ignore_https_errors"])
                self.assertFalse(ctx.kwargs["accept_downloads"])
                self.assertFalse(ctx.kwargs["bypass_csp"])
                self.assertNotIn("http_credentials", ctx.kwargs)
                self.assertNotIn("extra_http_headers", ctx.kwargs)
                self.assertNotIn("storage_state", ctx.kwargs)
                self.assertEqual(ctx.kwargs["is_mobile"], expected_mobile)
                self.assertEqual(ctx.kwargs["viewport"], expected_viewport)
                self.assertEqual(ctx.route_patterns, ["**/*"])
                self.assertEqual(ctx.clear_cookies_calls, 2)
                self.assertTrue(ctx.closed)
                self.assertTrue(browser.closed)
                self.assertTrue(all(p.closed for p in ctx.pages))

        # Test route handler blocks external, wrong loopback host, credentials, and data URLs.
        def blocking_handler(page: _FakePage, url: str):
            ctx_route = factory.browsers[0].contexts[0].route_handler
            ext_req = _FakeRequest("https://cdn.example.com/a.js", is_navigation=False, frame=page.main_frame)
            ext_route = _FakeRoute(ext_req)
            ctx_route(ext_route)
            self.assertEqual(ext_route.aborted, "blockedbyclient")
            # Aborted request firing requestfailed must NOT be double-counted.
            page.emit("requestfailed", ext_req)

            host_route = _FakeRoute(_FakeRequest("http://localhost:4173/a.js", is_navigation=False, frame=page.main_frame))
            ctx_route(host_route)
            self.assertEqual(host_route.aborted, "blockedbyclient")

            data_route = _FakeRoute(_FakeRequest("data:text/html,hi", is_navigation=False, frame=page.main_frame))
            ctx_route(data_route)
            self.assertEqual(data_route.aborted, "blockedbyclient")

            auth_route = _FakeRoute(
                _FakeRequest(
                    ORIGIN + "/api",
                    headers={"Authorization": "Bearer topsecret"},
                    is_navigation=False,
                    frame=page.main_frame,
                )
            )
            ctx_route(auth_route)
            self.assertEqual(auth_route.aborted, "blockedbyclient")

            cookie_route = _FakeRoute(
                _FakeRequest(
                    ORIGIN + "/api",
                    headers={"Cookie": "sid=supersecret"},
                    is_navigation=False,
                    frame=page.main_frame,
                )
            )
            ctx_route(cookie_route)
            self.assertEqual(cookie_route.aborted, "blockedbyclient")

            userinfo_route = _FakeRoute(
                _FakeRequest("http://user:pass@127.0.0.1:4173/a.js", is_navigation=False, frame=page.main_frame)
            )
            ctx_route(userinfo_route)
            self.assertEqual(userinfo_route.aborted, "blockedbyclient")

            ok_route = _FakeRoute(
                _FakeRequest(ORIGIN + "/assets/app.js?v=1", is_navigation=False, frame=page.main_frame)
            )
            ctx_route(ok_route)
            self.assertTrue(ok_route.continued)

            doc_req = _FakeRequest(url, frame=page.main_frame)
            resp = _FakeResponse(url, 200, headers={"Content-Type": "text/html"}, body=b"<title>Ok</title>", request=doc_req)
            return resp, "<title>Ok</title>"

        factory = _FakePlaywrightFactory(blocking_handler)
        _, diagnostics = cap.capture_pages(ORIGIN, ["/"], playwright_factory=factory)
        net = diagnostics["pages"][0]["network"]
        self.assertEqual(net["blocked_external_count"], 3)
        self.assertEqual(net["blocked_credentials_count"], 3)
        self.assertEqual(net["failed_count"], 0)
        raw_diag = json.dumps(diagnostics)
        self.assertNotIn("topsecret", raw_diag)
        self.assertNotIn("supersecret", raw_diag)

    def test_first_html_vs_dom_headers_console_network_redaction_and_verify(self):
        prefix = "a" * 245
        first_html = f"<title>{prefix}x</title><link rel='canonical' href='{BASE}'>"
        dom_html = (
            f"<title>{prefix}y</title><link rel='canonical' href='{BASE}'>"
            "<meta name='robots' content='noindex'>"
            '<script type="application/ld+json">{"@type":"Product"}</script>'
        )

        def handler(page: _FakePage, url: str):
            page.emit("console", SimpleNamespace(type="error", text="API_KEY=secretvalue"))
            page.emit("console", SimpleNamespace(type="warning", text="warn"))
            page.emit("pageerror", RuntimeError("TOKEN=tokensecret"))
            page.emit("requestfailed", _FakeRequest(ORIGIN + "/broken.js", is_navigation=False))
            page.emit("response", _FakeResponse(ORIGIN + "/api", 500))
            req = _FakeRequest(url, frame=page.main_frame)
            resp = _FakeResponse(
                url,
                200,
                headers_array=[
                    {"name": "Content-Type", "value": "text/html; charset=utf-8"},
                    {"name": "X-Robots-Tag", "value": "googlebot: noindex"},
                    {"name": "X-Robots-Tag", "value": "nofollow"},
                    {"name": "Set-Cookie", "value": "session=cookie_secret"},
                    {"name": "X-Secret-Token", "value": "header_secret"},
                    {"name": "Link", "value": "<http://127.0.0.1:4173/canon?sig=link_secret>; rel=\"canonical\""},
                ],
                body=first_html.encode("utf-8"),
                request=req,
            )
            return resp, dom_html

        factory = _FakePlaywrightFactory(handler)
        deployment, diagnostics = cap.capture_pages(ORIGIN, ["/"], playwright_factory=factory)
        self.assertEqual(deployment["/"]["status"], 200)
        self.assertEqual(deployment["/"]["robots"], "googlebot: noindex, nofollow")
        self.assertEqual(deployment["/"]["html"], dom_html)

        page_diag = diagnostics["pages"][0]
        self.assertEqual(page_diag["state"], "captured")
        self.assertTrue(page_diag["captured_at"].endswith("Z"))
        self.assertEqual(page_diag["redacted_header_count"], 2)
        self.assertEqual(page_diag["headers"]["link"], '</canon?[redacted]>; rel="canonical"')
        diff = page_diag["first_html_vs_dom"]
        self.assertTrue(diff["markup_changed"])
        self.assertTrue(diff["seo_changed"])
        self.assertIn("title", diff["changed_fields"])
        self.assertIn("robots", diff["changed_fields"])
        self.assertIn("noindex", diff["added_findings"])
        self.assertIn("Product", diff["schema_types_added"])

        self.assertEqual(page_diag["console"]["error_count"], 1)
        self.assertEqual(page_diag["console"]["warning_count"], 1)
        self.assertEqual(page_diag["console"]["page_error_count"], 1)
        self.assertEqual(page_diag["console"]["total_failure_count"], 2)
        self.assertEqual(page_diag["network"]["failed_count"], 1)
        self.assertEqual(page_diag["network"]["http_error_count"], 1)

        dumped = json.dumps(diagnostics)
        for secret in ("secretvalue", "tokensecret", "cookie_secret", "header_secret", "link_secret", prefix):
            self.assertNotIn(secret, dumped)

        # Compatibility check with gsc_deployment.py
        folder, pages = self._make_site(index=f"<title>{prefix}y</title><link rel='canonical' href='{BASE}'>")
        dep_path = self.root / "deployment.json"
        dep_path.write_text(json.dumps(deployment), encoding="utf-8")
        args = SimpleNamespace(before=folder, after=folder, deployment=dep_path, redirects=None, headers=None)
        result = {"regressions": []}
        dep.check(args, result, pages, pages)
        codes = {item["code"] for item in result["regressions"]}
        self.assertIn("header_noindex", codes)
        self.assertIn("render_noindex", codes)
        self.assertEqual(result["evidence"]["status_observed"], 1)
        self.assertEqual(result["evidence"]["render_observed"], 1)

    def test_redirect_chain_external_loop_and_limit(self):
        def chain_handler(page: _FakePage, url: str):
            r1 = _FakeRequest(ORIGIN + "/old/?s=q1", frame=page.main_frame)
            r1._response = _FakeResponse(
                r1.url, 301, headers={"Location": "/mid/?s=q2"}, request=r1
            )
            r2 = _FakeRequest(ORIGIN + "/mid/?s=q2", redirected_from=r1, frame=page.main_frame)
            r2._response = _FakeResponse(
                r2.url, 301, headers={"Location": ORIGIN + "/new/"}, request=r2
            )
            r3 = _FakeRequest(ORIGIN + "/new/", redirected_from=r2, frame=page.main_frame)
            final = _FakeResponse(
                r3.url, 200, headers={"Content-Type": "text/html"}, body=b"<title>New</title>", request=r3
            )
            return final, "<title>New</title>"

        deployment, diagnostics = cap.capture_pages(
            ORIGIN, ["/old/"], playwright_factory=_FakePlaywrightFactory(chain_handler)
        )
        self.assertEqual(deployment["/old/"], {"status": 301, "location": "/mid/"})
        self.assertEqual(deployment["/mid/"], {"status": 301, "location": "/new/"})
        self.assertEqual(deployment["/new/"]["status"], 200)
        chain = diagnostics["pages"][0]["redirect_chain"]
        self.assertEqual([h["path"] for h in chain], ["/old/", "/mid/", "/new/"])
        self.assertTrue(chain[0]["had_query"])
        self.assertTrue(chain[0]["location_had_query"])
        self.assertNotIn("q1", json.dumps(diagnostics))
        self.assertNotIn("q2", json.dumps(diagnostics))

        folder, pages = self._make_site(**{"new/index": "<title>New</title>"})
        dep_path = self.root / "chain.json"
        dep_path.write_text(json.dumps(deployment), encoding="utf-8")
        result = {"regressions": []}
        dep.check(
            SimpleNamespace(before=folder, after=folder, deployment=dep_path, redirects=None, headers=None),
            result,
            pages,
            pages,
        )
        chain_codes = {r["code"] for r in result["regressions"]}
        self.assertIn("redirect_chain", chain_codes)
        self.assertNotIn("redirect_bad_target", chain_codes)

        # Redirect limit
        _, limited_diag = cap.capture_pages(
            ORIGIN, ["/old/"], max_redirects=1, playwright_factory=_FakePlaywrightFactory(chain_handler)
        )
        self.assertEqual(limited_diag["pages"][0]["state"], "failed")
        self.assertEqual(limited_diag["pages"][0]["error_code"], "redirect_limit")

        # External redirect
        def ext_handler(page: _FakePage, url: str):
            r = _FakeRequest(url, frame=page.main_frame)
            resp = _FakeResponse(
                url, 301, headers={"Location": "https://evil.example/steal?token=xyz"}, request=r
            )
            return resp, ""

        ext_dep, ext_diag = cap.capture_pages(
            ORIGIN, ["/old/"], playwright_factory=_FakePlaywrightFactory(ext_handler)
        )
        self.assertEqual(ext_diag["pages"][0]["state"], "failed")
        self.assertEqual(ext_diag["pages"][0]["error_code"], "external_redirect_blocked")
        self.assertNotIn("location", ext_dep["/old/"])
        combined = json.dumps({"dep": ext_dep, "diag": ext_diag})
        self.assertNotIn("evil.example", combined)
        self.assertNotIn("xyz", combined)

        # Redirect loop
        def loop_handler(page: _FakePage, url: str):
            r1 = _FakeRequest(ORIGIN + "/a/", frame=page.main_frame)
            r1._response = _FakeResponse(r1.url, 301, headers={"Location": "/b/"}, request=r1)
            r2 = _FakeRequest(ORIGIN + "/b/", redirected_from=r1, frame=page.main_frame)
            r2._response = _FakeResponse(r2.url, 301, headers={"Location": "/a/"}, request=r2)
            r3 = _FakeRequest(ORIGIN + "/a/", redirected_from=r2, frame=page.main_frame)
            resp = _FakeResponse(r3.url, 301, headers={"Location": "/b/"}, request=r3)
            return resp, ""

        _, loop_diag = cap.capture_pages(
            ORIGIN, ["/a/"], playwright_factory=_FakePlaywrightFactory(loop_handler)
        )
        self.assertEqual(loop_diag["pages"][0]["state"], "failed")
        self.assertEqual(loop_diag["pages"][0]["error_code"], "redirect_loop")

    def test_failed_states_timeouts_http_errors_and_screenshots(self):
        def timeout_handler(_page: _FakePage, _url: str):
            return _FakeTimeoutError("secret http://127.0.0.1:4173/?tok=999")

        _, diag = cap.capture_pages(
            ORIGIN, ["/"], playwright_factory=_FakePlaywrightFactory(timeout_handler)
        )
        self.assertEqual(diag["pages"][0]["state"], "failed")
        self.assertEqual(diag["pages"][0]["error_code"], "navigation_timeout")
        self.assertNotIn("999", json.dumps(diag))

        def none_handler(_page: _FakePage, _url: str):
            return None, ""

        _, diag = cap.capture_pages(
            ORIGIN, ["/"], playwright_factory=_FakePlaywrightFactory(none_handler)
        )
        self.assertEqual(diag["pages"][0]["error_code"], "no_response")

        def json_handler(page: _FakePage, url: str):
            req = _FakeRequest(url, frame=page.main_frame)
            resp = _FakeResponse(url, 200, headers={"Content-Type": "application/json"}, body=b"{}", request=req)
            return resp, "{}"

        dep_json, diag = cap.capture_pages(
            ORIGIN, ["/api/"], playwright_factory=_FakePlaywrightFactory(json_handler)
        )
        self.assertEqual(diag["pages"][0]["state"], "failed")
        self.assertEqual(diag["pages"][0]["error_code"], "non_html_content_type")
        self.assertNotIn("html", dep_json["/api/"])

        def large_handler(page: _FakePage, url: str):
            req = _FakeRequest(url, frame=page.main_frame)
            big = "x" * 2048
            resp = _FakeResponse(url, 200, headers={"Content-Type": "text/html"}, body=big.encode("utf-8"), request=req)
            return resp, big

        dep_large, diag = cap.capture_pages(
            ORIGIN, ["/big/"], max_html_bytes=1024, playwright_factory=_FakePlaywrightFactory(large_handler)
        )
        self.assertEqual(diag["pages"][0]["state"], "failed")
        self.assertEqual(diag["pages"][0]["error_code"], "html_too_large")
        self.assertNotIn("html", dep_large["/big/"])

        def not_found_handler(page: _FakePage, url: str):
            req = _FakeRequest(url, frame=page.main_frame)
            resp = _FakeResponse(url, 404, headers={"Content-Type": "text/plain"}, body=b"missing", request=req)
            return resp, "missing"

        dep_404, diag = cap.capture_pages(
            ORIGIN, ["/missing/"], playwright_factory=_FakePlaywrightFactory(not_found_handler)
        )
        self.assertEqual(dep_404["/missing/"]["status"], 404)
        self.assertEqual(diag["pages"][0]["state"], "captured")
        self.assertTrue(diag["pages"][0]["http_error"])
        self.assertEqual(diag["summary"]["http_error_routes"], 1)

        # Total deadline stops subsequent routes cleanly.
        tick = [0.0]

        def fake_monotonic():
            tick[0] += 2.0
            return tick[0]

        def ok_handler(page: _FakePage, url: str):
            req = _FakeRequest(url, frame=page.main_frame)
            return _FakeResponse(url, 200, headers={"Content-Type": "text/html"}, body=b"ok", request=req), "ok"

        with patch("gsc_capture.time.monotonic", side_effect=fake_monotonic):
            _, deadline_diag = cap.capture_pages(
                ORIGIN, ["/a/", "/b/"], total_timeout_s=1, playwright_factory=_FakePlaywrightFactory(ok_handler)
            )
        self.assertEqual(deadline_diag["pages"][0]["error_code"], "capture_limit_exceeded")

        # Screenshot success and size limit
        shot_dir = self.root / "shots"
        _, shot_diag = cap.capture_pages(
            ORIGIN, ["/a/b/"], screenshot_dir=shot_dir, playwright_factory=_FakePlaywrightFactory(ok_handler)
        )
        shot = shot_diag["pages"][0]["screenshot"]
        self.assertTrue(shot["captured"])
        self.assertNotIn("/", shot["file"])
        self.assertTrue((shot_dir / shot["file"]).is_file())

        def big_shot_handler(page: _FakePage, url: str):
            page._screenshot_bytes = b"x" * 2048
            req = _FakeRequest(url, frame=page.main_frame)
            return _FakeResponse(url, 200, headers={"Content-Type": "text/html"}, body=b"ok", request=req), "ok"

        _, big_shot_diag = cap.capture_pages(
            ORIGIN,
            ["/a/"],
            screenshot_dir=self.root / "shots2",
            max_screenshot_bytes=1024,
            playwright_factory=_FakePlaywrightFactory(big_shot_handler),
        )
        self.assertEqual(big_shot_diag["pages"][0]["state"], "failed")
        self.assertEqual(big_shot_diag["pages"][0]["error_code"], "screenshot_too_large")

        # Per-page request limit aborts excess subresource requests.
        def runaway_handler(page: _FakePage, url: str):
            ctx_route = req_factory.browsers[0].contexts[0].route_handler
            first_req = _FakeRoute(_FakeRequest(ORIGIN + "/a.js", is_navigation=False, frame=page.main_frame))
            second_req = _FakeRoute(_FakeRequest(ORIGIN + "/b.js", is_navigation=False, frame=page.main_frame))
            ctx_route(first_req)
            ctx_route(second_req)
            self.assertTrue(first_req.continued)
            self.assertEqual(second_req.aborted, "blockedbyclient")
            doc_req = _FakeRequest(url, frame=page.main_frame)
            return _FakeResponse(url, 200, headers={"Content-Type": "text/html"}, body=b"ok", request=doc_req), "ok"

        req_factory = _FakePlaywrightFactory(runaway_handler)
        _, req_diag = cap.capture_pages(
            ORIGIN, ["/"], max_requests_per_page=1, playwright_factory=req_factory
        )
        self.assertEqual(req_diag["pages"][0]["network"]["request_limit_count"], 1)

    def test_import_captured_json_without_playwright_and_cli_outputs(self):
        bundle = {
            "schema_version": 1,
            "origin": ORIGIN,
            "device": "mobile",
            "captured_at": "2026-12-27T16:00:00Z",
            "pages": [
                {
                    "path": "/old/",
                    "state": "captured",
                    "status": 301,
                    "location": "/new/",
                    "headers": {"Set-Cookie": "sid=hidden", "X-Robots-Tag": "index"},
                    "redirect_chain": [
                        {"path": "/old/", "status": 301, "location": "/new/"},
                        {
                            "path": "/new/",
                            "status": 200,
                            "headers": {"content-type": "text/html", "x-robots-tag": "nofollow"},
                        },
                    ],
                    "first_html": "<title>Old</title>",
                    "dom": "<title>New</title><meta name='robots' content='noindex'>",
                    "console": {"error_count": 1, "warning_count": 2, "page_error_count": 0},
                    "network": {"failed_count": 1, "http_error_count": 0},
                },
                {
                    "path": "/broken/",
                    "state": "failed",
                    "error_code": "raw exception secret",
                },
            ],
        }
        bundle_path = self.root / "bundle.json"
        bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
        dep_out = self.root / "dep.json"
        diag_out = self.root / "diag.json"
        stdout = io.StringIO()
        with patch.dict(sys.modules, {"playwright": None, "playwright.sync_api": None}):
            with contextlib.redirect_stdout(stdout):
                exit_code = cap.main(
                    [
                        "--origin",
                        ORIGIN,
                        "--import-json",
                        str(bundle_path),
                        "--deployment-out",
                        str(dep_out),
                        "--diagnostics-out",
                        str(diag_out),
                    ]
                )
        self.assertEqual(exit_code, 1)
        deployment = json.loads(dep_out.read_text(encoding="utf-8"))
        diagnostics = json.loads(diag_out.read_text(encoding="utf-8"))
        self.assertEqual(deployment["/old/"], {"status": 301, "location": "/new/"})
        self.assertEqual(deployment["/new/"]["status"], 200)
        self.assertEqual(deployment["/new/"]["robots"], "nofollow")
        self.assertIn("noindex", deployment["/new/"]["html"])
        self.assertEqual(diagnostics["source"], "import_capture_json")
        self.assertEqual(diagnostics["summary"]["failed_routes"], 1)
        self.assertEqual(diagnostics["pages"][1]["error_code"], "import_failed_state")
        self.assertNotIn("hidden", json.dumps(diagnostics))
        self.assertNotIn("raw exception secret", json.dumps(diagnostics))
        self.assertEqual(diagnostics["pages"][0]["console"]["total_failure_count"], 1)
        self.assertIn("noindex", diagnostics["pages"][0]["first_html_vs_dom"]["added_findings"])

        # Refuse overwrite without --overwrite
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                cap.main(
                    [
                        "--origin",
                        ORIGIN,
                        "--import-json",
                        str(bundle_path),
                        "--deployment-out",
                        str(dep_out),
                        "--diagnostics-out",
                        str(diag_out),
                    ]
                )
        self.assertEqual(ctx.exception.code, 2)

        # Reject mismatched origin and unknown keys
        with self.assertRaises(ValueError):
            cap.import_captured_json(bundle, "http://localhost:4173")
        bad_bundle = dict(bundle, extra="nope")
        with self.assertRaises(ValueError):
            cap.import_captured_json(bad_bundle, ORIGIN)

        # Plain gsc_deployment.py JSON map import
        plain_map = {"/": {"status": 200, "html": "<title>Home</title>"}}
        dep_map, diag_map = cap.import_captured_json(plain_map, ORIGIN)
        self.assertEqual(dep_map, plain_map)
        self.assertEqual(diag_map["source"], "import_deployment_json")
        self.assertFalse(diag_map["pages"][0]["first_html_vs_dom"]["first_html_available"])
        self.assertIsNone(diag_map["pages"][0]["console"])
        self.assertIsNone(diag_map["pages"][0]["network"])

        # Reject invalid CLI options in import mode and out-of-range limits
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                cap.main(
                    [
                        "--origin",
                        ORIGIN,
                        "--import-json",
                        str(bundle_path),
                        "--path",
                        "/",
                        "--deployment-out",
                        str(self.root / "d2.json"),
                        "--diagnostics-out",
                        str(self.root / "g2.json"),
                    ]
                )
        self.assertEqual(ctx.exception.code, 2)

        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                cap.main(
                    [
                        "--origin",
                        ORIGIN,
                        "--import-json",
                        str(bundle_path),
                        "--max-pages",
                        "999",
                        "--deployment-out",
                        str(self.root / "d3.json"),
                        "--diagnostics-out",
                        str(self.root / "g3.json"),
                    ]
                )
        self.assertEqual(ctx.exception.code, 2)

        # Reject identical output files
        same_path = self.root / "same.json"
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                cap.main(
                    [
                        "--origin",
                        ORIGIN,
                        "--import-json",
                        str(bundle_path),
                        "--deployment-out",
                        str(same_path),
                        "--diagnostics-out",
                        str(same_path),
                    ]
                )
        self.assertEqual(ctx.exception.code, 2)

    def test_deployment_review_fixes(self):
        old_dir = self.root / "old"
        new_dir = self.root / "new"
        old_dir.mkdir()
        new_dir.mkdir()
        (old_dir / "old.html").write_text("<title>Old</title>", encoding="utf-8")
        (new_dir / "index.html").write_text(f"<title>New</title><link rel='canonical' href='{BASE}'>", encoding="utf-8")
        old_pages = scan(old_dir, BASE)
        new_pages = scan(new_dir, BASE)
        ev = self.root / "ev.json"
        args = SimpleNamespace(before=old_dir, after=new_dir, deployment=ev, redirects=None, headers=None)

        # null status must not count as status_observed
        ev.write_text(json.dumps({"/": {"status": None}}), encoding="utf-8")
        result = compare(old_pages, new_pages)
        dep.check(args, result, old_pages, new_pages)
        self.assertEqual(result["evidence"]["status_observed"], 0)

        # backslash in route or location must be rejected
        for payload in [{"/\\evil.com": {"status": 200}}, {"/a": {"status": 301, "location": "/\\evil.com"}}]:
            ev.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaises(ValueError):
                dep.check(args, compare(old_pages, new_pages), old_pages, new_pages)

        # rendered noindex on redirect target must block redirect and keep removed_page
        ev.write_text(
            json.dumps(
                {
                    "/old.html": {"status": 301, "location": "/"},
                    "/": {"status": 200, "html": "<meta name='robots' content='noindex'>"},
                }
            ),
            encoding="utf-8",
        )
        result = compare(old_pages, new_pages)
        dep.check(args, result, old_pages, new_pages)
        codes = {item["code"] for item in result["regressions"]}
        self.assertIn("redirect_bad_target", codes)
        self.assertIn("removed_page", codes)
        self.assertIn("render_noindex", codes)
