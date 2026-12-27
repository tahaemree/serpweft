"""Pure framework route, template, and snippet analysis without disk reads or evaluation."""

from collections import defaultdict
import re
from urllib.parse import urlsplit

import gsc_ops

FRAMEWORKS = ("next", "nuxt", "astro", "react", "laravel", "wordpress", "flutter")
_SAFE_PATH = re.compile(r"[\w./\[\]()-]{1,300}")
_STATIC_SLUG = re.compile(r"[\w-]+(?:/[\w-]+)*")
_STATIC_ROUTE = re.compile(r"/(?:[\w-]+(?:/[\w-]+)*/?)?")
_DYNAMIC_FILE = re.compile(r"\[|\(\.{1,3}\)")
_GROUP_SEG = re.compile(r"\([\w-]+\)")
_CTRL_OR_SLASH = re.compile(r"[\x00-\x1f\\]")
_MAX_FILES, _MAX_PAGES, _MAX_SNIPPETS = 10_000, 10_000, 200
_MAX_SNIPPET_CHARS, _MAX_TOTAL_SNIPPET_CHARS = 16_000, 512_000

_EXT = r"(?:tsx|jsx|ts|js)"
_NEXT_LAYOUT = re.compile(rf"^(?:src/)?app/(.+/)?layout\.{_EXT}$")
_NEXT_PAGE = re.compile(rf"^(?:src/)?app/(.+/)?page\.{_EXT}$")
_NEXT_APP_SHELL = re.compile(rf"^(?:src/)?pages/_(?:app|document)\.{_EXT}$")
_NEXT_MIDDLEWARE = re.compile(rf"^(?:src/)?middleware\.{_EXT}$")
_NEXT_META_FILE = re.compile(rf"^(?:src/)?app/(?:robots|sitemap|metadata)\.{_EXT}$")
_WP_SHARED = re.compile(r"(?:^|/)(?:header|footer|functions|index|page|single|archive)\.php$")
_WP_PAGE_TPL = re.compile(r"(?:^|/)page-([\w-]+)\.php$")
_WP_FRONT = re.compile(r"(?:^|/)front-page\.php$")

_ROUTE_PATH = re.compile(r"(?:<Route\b[^>]{0,200}\bpath\s*=\s*|\bpath\s*:\s*)['\"]([^'\"]{1,200})['\"]")
_ASTRO_IMPORT = re.compile(r"from\s+['\"]([^'\"]{1,200}\.astro)['\"]")
_LARAVEL_VIEW = re.compile(
    r"Route::view\(\s*['\"]([^'\"]{1,200})['\"]\s*,\s*['\"]([\w./-]{1,200})['\"]"
)
_LARAVEL_GET_VIEW = re.compile(
    r"Route::get\(\s*['\"]([^'\"]{1,200})['\"]\s*,\s*(?:fn\s*\(\)\s*=>|function\s*\(\)\s*\{[^}]{0,200}return)\s*view\(\s*['\"]([\w./-]{1,200})['\"]"
)
_LARAVEL_ROUTE = re.compile(r"Route::(?:get|view|redirect)\(\s*['\"]([^'\"]{1,200})['\"]")
_LARAVEL_EXTENDS = re.compile(r"@extends\(\s*['\"]([\w./-]{1,200})['\"]")
_NUXT_REF = re.compile(r"\b(layout|middleware)\s*:\s*['\"]([\w-]+)['\"]")
_WP_INCLUDE = re.compile(r"\bget_(header|footer)\(\s*(?:['\"]([\w-]{1,100})['\"])?\s*\)")

_SIGNALS = {
    "common": (
        ("noindex", r"\bnoindex\b", re.I),
        ("robots_directive", r"\brobots\b", re.I),
        ("canonical", r"\bcanonical\b", re.I),
        ("redirect", r"\b(?:NextResponse\.redirect|Route::redirect|wp_redirect)\b|<Navigate\b", 0),
    ),
    "next": (
        ("dynamic_metadata", r"\bgenerateMetadata\b", 0),
        ("static_metadata", r"\bexport\s+const\s+metadata\b", 0),
        ("middleware_rewrite", r"\bNextResponse\.rewrite\b", 0),
        ("middleware_matcher", r"\bmatcher\s*:", 0),
        ("robots_header", r"X-Robots-Tag", re.I),
    ),
    "nuxt": (
        ("use_head", r"\buseHead\s*\(", 0),
        ("use_seo_meta", r"\buse(?:Server)?SeoMeta\s*\(", 0),
        ("page_meta", r"\bdefinePageMeta\s*\(", 0),
        ("route_rules", r"\brouteRules\b", 0),
    ),
    "react": (
        ("react_router", r"\b(?:createBrowserRouter|BrowserRouter|RouterProvider)\b|<Routes?\b", 0),
        ("helmet", r"\b(?:HelmetProvider|react-helmet(?:-async)?)\b|<Helmet\b", 0),
        ("meta_description", r"<meta\b[^>]{0,120}\bname=['\"]description['\"]", re.I),
    ),
    "astro": (("layout_slot", r"<slot\b", 0), ("metadata", r"<title\b|\bdescription\b", re.I)),
    "laravel": (
        ("blade_view", r"\bview\s*\(", 0),
        ("metadata", r"<title\b|@yield\(\s*['\"]title['\"]|@section\(\s*['\"]title['\"]", re.I),
    ),
    "wordpress": (
        ("named_template", r"Template\s+Name\s*:", 0),
        ("template_part", r"\bget_template_part\s*\(", 0),
        ("wp_head", r"\bwp_head\s*\(", 0),
        ("title_tag_support", r"add_theme_support\(\s*['\"]title-tag['\"]", 0),
        ("seo_hook", r"\b(?:wp_robots|rel_canonical|document_title|wpseo_|rank_math)\b", 0),
        ("rewrite_rule", r"\badd_rewrite_rule\s*\(", 0),
    ),
    "flutter": (
        ("base_href", r"<base\s+href=", re.I),
        ("flutter_bootstrap", r"flutter_bootstrap\.js|main\.dart\.js", 0),
        ("flutter_router", r"\b(?:GoRoute|MaterialApp)\s*\(", 0),
        ("url_strategy", r"\b(?:usePathUrlStrategy|setUrlStrategy)\b", 0),
        ("metadata", r"<title\b", re.I),
    ),
}
_COMPILED = {k: tuple((n, re.compile(p, f)) for n, p, f in v) for k, v in _SIGNALS.items()}


def _safe_path(path):
    return (
        isinstance(path, str)
        and bool(_SAFE_PATH.fullmatch(path))
        and not path.startswith("/")
        and not path.endswith("/")
        and all(part not in ("", ".", "..") for part in path.split("/"))
    )


def _valid_url(url):
    if not isinstance(url, str) or _CTRL_OR_SLASH.search(url):
        return False
    p = urlsplit(url)
    return (
        p.scheme in ("https", "http")
        and bool(p.hostname)
        and not p.query
        and not p.fragment
        and not p.username
        and p.password is None
    )


def _validate(data):
    if not isinstance(data, dict) or data["framework"] not in FRAMEWORKS:
        raise ValueError("Invalid framework input.")
    raw_files, pages = data["files"], data["pages"]
    if not isinstance(raw_files, (list, tuple, set)) or len(raw_files) > _MAX_FILES:
        raise ValueError("Invalid files inventory.")
    inventory = set()
    for item in raw_files:
        if not _safe_path(item):
            raise ValueError("Unsafe tracked file path.")
        inventory.add(item)
    if not isinstance(pages, dict) or len(pages) > _MAX_PAGES:
        raise ValueError("Invalid pages mapping.")
    for url, build in pages.items():
        if (
            not _valid_url(url)
            or not isinstance(build, str)
            or not build
            or build.startswith("/")
            or _CTRL_OR_SLASH.search(build)
            or ".." in build.split("/")
        ):
            raise ValueError("Invalid page or build entry.")
    manifest = {} if data.get("manifest") is None else data["manifest"]
    if not isinstance(manifest, dict) or any(
        not _valid_url(u) or not _safe_path(p) or p not in inventory for u, p in manifest.items()
    ):
        raise ValueError("Invalid manifest entry.")
    snippets = {} if data.get("snippets") is None else data["snippets"]
    if not isinstance(snippets, dict) or len(snippets) > _MAX_SNIPPETS:
        raise ValueError("Invalid snippets mapping.")
    total = 0
    for name, text in snippets.items():
        if (
            not _safe_path(name)
            or name not in inventory
            or not isinstance(text, str)
            or "\x00" in text
            or len(text) > _MAX_SNIPPET_CHARS
        ):
            raise ValueError("Invalid or oversized snippet.")
        total += len(text)
    if total > _MAX_TOTAL_SNIPPET_CHARS:
        raise ValueError("Total snippet size exceeded.")
    return data["framework"], inventory, pages, manifest, snippets


def _view_path(name):
    cand = "resources/views/" + name.replace(".", "/") + ".blade.php"
    return cand if _safe_path(cand) else None


def _unique(inventory, pred):
    hits = [f for f in inventory if pred(f)]
    return hits[0] if len(hits) == 1 else None


def _scan_snippets(framework, inventory, snippets):
    signals, static_hits, refs, dynamic = {}, defaultdict(list), defaultdict(set), set()
    for path, text in snippets.items():
        found = {n for n, pat in (*_COMPILED["common"], *_COMPILED[framework]) if pat.search(text)}
        if found:
            signals[path] = sorted(found)
        if framework in ("react", "flutter"):
            reason = "react_router_static_path" if framework == "react" else "flutter_static_route"
            for raw in _ROUTE_PATH.findall(text):
                if any(c in raw for c in ":*{}<>?"):
                    dynamic.add(f"{path}:{raw}")
                elif _STATIC_ROUTE.fullmatch(raw):
                    static_hits[raw.strip("/")].append((path, reason))
        elif framework == "astro":
            for target in _ASTRO_IMPORT.findall(text):
                tail = target.replace("\\", "/").lstrip("./~@")
                if hit := _unique(
                    inventory,
                    lambda f: f.startswith("src/layouts/") and (f == tail or f.endswith("/" + tail)),
                ):
                    refs[hit].add(path)
        elif framework == "nuxt":
            for kind, name in _NUXT_REF.findall(text):
                target = f"layouts/{name}.vue"
                if kind == "layout" and target in inventory:
                    refs[target].add(path)
                elif kind == "middleware" and (
                    hit := _unique(
                        inventory, lambda f: f in (f"middleware/{name}.ts", f"middleware/{name}.js")
                    )
                ):
                    refs[hit].add(path)
        elif framework == "laravel":
            for raw in _LARAVEL_ROUTE.findall(text):
                if any(c in raw for c in ":*{}<>?"):
                    dynamic.add(f"{path}:{raw}")
            for pat in (_LARAVEL_VIEW, _LARAVEL_GET_VIEW):
                for raw, view in pat.findall(text):
                    if _STATIC_ROUTE.fullmatch(raw) and (t := _view_path(view)) and t in inventory:
                        static_hits[raw.strip("/")].append((t, "laravel_route_view"))
            for view in _LARAVEL_EXTENDS.findall(text):
                if (t := _view_path(view)) and t in inventory:
                    refs[t].add(path)
        elif framework == "wordpress":
            parent = path.rsplit("/", 1)[0] + "/" if "/" in path else ""
            for kind, name in _WP_INCLUDE.findall(text):
                target = f"{kind}-{name}.php" if name else f"{kind}.php"
                hit = (
                    parent + target
                    if parent + target in inventory
                    else _unique(inventory, lambda f: f == target or f.endswith("/" + target))
                )
                if hit:
                    refs[hit].add(path)
    return signals, static_hits, refs, dynamic


def _static_candidates(framework, inventory, slug_urls, known, static_hits):
    raw = defaultdict(dict)
    for slug, hits in static_hits.items():
        for url in slug_urls.get(slug, ()):
            if url not in known:
                for path, reason in hits:
                    raw[url].setdefault(path, reason)
    if framework == "next":
        for path in inventory:
            if (
                (m := _NEXT_PAGE.fullmatch(path))
                and not _DYNAMIC_FILE.search(path)
                and "(" in (m.group(1) or "")
            ):
                slug = "/".join(
                    s for s in (m.group(1) or "").split("/") if s and not _GROUP_SEG.fullmatch(s)
                )
                for url in slug_urls.get(slug, ()):
                    if url not in known:
                        raw[url].setdefault(path, "next_route_group")
    elif framework == "wordpress":
        if front := _unique(inventory, lambda f: bool(_WP_FRONT.search(f))):
            for url in slug_urls.get("", ()):
                if url not in known:
                    raw[url].setdefault(front, "wordpress_front_page")
        for path in inventory:
            if m := _WP_PAGE_TPL.search(path):
                for url in slug_urls.get(m.group(1), ()):
                    if url not in known:
                        raw[url].setdefault(path, "wordpress_page_template")
    return raw


def _shared_templates(framework, inventory, slugs, assigned, refs, signals):
    all_urls, shared = sorted(slugs), {}

    def add(path, role, scope, urls):
        uniq = sorted(set(urls))
        shared[path] = {
            "role": role,
            "scope": scope,
            "signals": signals.get(path, []),
            "affected_urls": uniq,
            "affected_count": len(uniq),
            "sibling_count": max(0, len(uniq) - 1),
        }

    def linked(path):
        return [u for u, f in assigned.items() if f in refs.get(path, ())]

    for path in sorted(inventory):
        if framework == "next":
            if m := _NEXT_LAYOUT.fullmatch(path):
                raw_dir = m.group(1) or ""
                if "(" in raw_dir:
                    root = path.rsplit("/", 1)[0] + "/"
                    add(
                        path,
                        "layout",
                        "prefix",
                        [u for u, f in assigned.items() if f and f.startswith(root)],
                    )
                else:
                    pfx = raw_dir.strip("/")
                    add(
                        path,
                        "layout",
                        "global" if not pfx else "prefix",
                        [u for u, s in slugs.items() if not pfx or s == pfx or s.startswith(pfx + "/")],
                    )
            elif _NEXT_APP_SHELL.fullmatch(path):
                add(
                    path,
                    "shell",
                    "global",
                    [u for u, f in assigned.items() if f and "pages/" in f] or all_urls,
                )
            elif _NEXT_MIDDLEWARE.fullmatch(path):
                add(path, "middleware", "global", all_urls)
            elif _NEXT_META_FILE.fullmatch(path):
                add(path, "metadata_file", "global", all_urls)
        elif framework == "nuxt":
            if path in ("app.vue", "error.vue", "layouts/default.vue") or path.startswith(
                "nuxt.config."
            ):
                add(
                    path,
                    "head"
                    if path == "app.vue"
                    else ("layout" if path.startswith("layouts/") else "config"),
                    "global",
                    all_urls,
                )
            elif path.startswith(("layouts/", "middleware/")):
                urls = linked(path)
                add(
                    path,
                    "layout" if path.startswith("layouts/") else "middleware",
                    "referenced" if urls else "unreferenced",
                    urls,
                )
        elif framework == "astro":
            if path.startswith("src/layouts/") and path.endswith(".astro"):
                urls = linked(path)
                add(path, "layout", "referenced" if urls else "unreferenced", urls)
            elif path.startswith(("astro.config.", "src/middleware.")):
                add(path, "middleware" if "middleware" in path else "config", "global", all_urls)
        elif framework == "react":
            if path in ("index.html", "public/index.html") or re.fullmatch(
                rf"src/(?:App|main|router|routes)\.{_EXT}", path
            ):
                add(path, "shell" if path.endswith(".html") else "router", "global", all_urls)
        elif framework == "laravel":
            if path == "routes/web.php":
                add(path, "route_file", "global", all_urls)
            elif path.startswith(("resources/views/layouts/", "resources/views/components/layout")):
                urls = linked(path)
                add(path, "layout", "referenced" if urls else "unreferenced", urls)
        elif framework == "wordpress":
            if _WP_SHARED.search(path):
                add(path, "template", "global", all_urls)
            elif path in refs:
                add(path, "template", "referenced", linked(path))
        elif framework == "flutter" and path in (
            "web/index.html",
            "index.html",
            "web/manifest.json",
            "lib/main.dart",
        ):
            add(
                path,
                "shell"
                if path.endswith(".html")
                else ("manifest" if path.endswith(".json") else "router"),
                "global",
                all_urls,
            )
    return shared


def frameworks(data):
    """Deepen gsc_ops.routes() with verified/candidate status, snippets, and template impact."""
    framework, inventory, pages, manifest, snippets = _validate(data)
    base = gsc_ops.routes(
        {"framework": framework, "files": sorted(inventory), "pages": pages, "manifest": manifest}
    )
    known = base["by_url"]
    slugs = {url: urlsplit(url).path.strip("/") for url in pages}
    slug_urls = defaultdict(list)
    for url, slug in slugs.items():
        if not slug or _STATIC_SLUG.fullmatch(slug):
            slug_urls[slug].append(url)
    signals, static_hits, refs, dynamic = _scan_snippets(framework, inventory, snippets)
    dynamic.update(f for f in inventory if _DYNAMIC_FILE.search(f))
    raw_cands = _static_candidates(framework, inventory, slug_urls, known, static_hits)
    verified = {url: path for url, path in known.items() if url in manifest}
    candidates = {
        url: {"file": path, "reason": "convention"}
        for url, path in known.items()
        if url not in manifest
    }
    ambiguous = {}
    for url, opts in raw_cands.items():
        if len(opts) == 1:
            path, reason = next(iter(opts.items()))
            candidates[url] = {"file": path, "reason": reason}
        else:
            ambiguous[url] = sorted(opts)
    assigned = {u: known.get(u) or (candidates[u]["file"] if u in candidates else None) for u in pages}
    by_file = defaultdict(list)
    for u, f in assigned.items():
        if f:
            by_file[f].append(u)
    shared = _shared_templates(framework, inventory, slugs, assigned, refs, signals)
    url_shared = defaultdict(list)
    for tpl, info in shared.items():
        for u in info["affected_urls"]:
            url_shared[u].append(tpl)
    tags = {t for items in signals.values() for t in items}
    checks = {
        c
        for cond, c in (
            (not snippets, "supply_snippets_for_deeper_checks"),
            (dynamic, "explicit_manifest_for_dynamic_routes"),
            (candidates, "verify_candidate_mappings"),
            (ambiguous, "resolve_ambiguous_routes"),
            (
                any(v["affected_count"] > 1 for v in shared.values())
                or any(len(v) > 1 for v in by_file.values()),
                "verify_shared_template_siblings",
            ),
            (
                tags & {"middleware_rewrite", "middleware_matcher", "robots_header", "redirect"},
                "review_middleware_redirects_and_headers",
            ),
            (tags & {"noindex", "robots_directive"}, "verify_indexing_directives"),
            ("canonical" in tags, "verify_canonical_tags"),
            (
                tags & {"dynamic_metadata", "use_head", "use_seo_meta", "helmet"},
                "review_dynamic_metadata",
            ),
            (
                framework == "flutter"
                or (framework == "react" and any(p.endswith("index.html") for p in shared)),
                "spa_shell_requires_rendered_snapshots",
            ),
            (
                framework == "flutter" and ("base_href" in tags or "web/index.html" in shared),
                "verify_flutter_base_href",
            ),
            (
                framework == "wordpress" and tags & {"seo_hook", "rewrite_rule"},
                "verify_wordpress_seo_plugins_and_rewrites",
            ),
        )
        if cond
    }
    routes_out, unknown_count = {}, 0
    for url in sorted(pages):
        path, tpls = assigned[url], sorted(url_shared[url])
        if url in verified:
            status, reason = "verified", "manifest"
        elif url in candidates:
            status, reason = "candidate", candidates[url]["reason"]
        elif url in ambiguous:
            status, reason = "ambiguous", "multiple_static_matches"
        else:
            status, reason, unknown_count = "unknown", "unmapped", unknown_count + 1
            checks.add("explicit_manifest_for_unknown_routes")
        r_checks = (
            ["verify_candidate_mappings"]
            if status == "candidate"
            else ["resolve_ambiguous_routes"]
            if status == "ambiguous"
            else ["explicit_manifest_for_unknown_routes"]
            if status == "unknown"
            else []
        )
        if tpls:
            r_checks.append("check_shared_templates")
        union = {u for tpl in tpls for u in shared[tpl]["affected_urls"]}
        routes_out[url] = {
            "status": status,
            "file": path,
            "reason": reason,
            **({"options": ambiguous[url]} if url in ambiguous else {}),
            "shared_files": tpls,
            "sibling_count": max(0, len(by_file[path]) - 1) if path else 0,
            "shared_sibling_count": len(union - {url}),
            "signals": signals.get(path, []) if path else [],
            "checks": r_checks,
        }
    return {
        "framework": framework,
        "by_url": base["by_url"],
        "sources": base["sources"],
        "unknown": base["unknown"],
        "verified": verified,
        "candidates": candidates,
        "routes": routes_out,
        "shared_templates": shared,
        "dynamic_paths": sorted(dynamic),
        "signals": signals,
        "checks": sorted(checks),
        "summary": {
            "total_urls": len(pages),
            "verified": len(verified),
            "candidate": len(candidates),
            "ambiguous": len(ambiguous),
            "unknown": unknown_count,
            "shared_templates": len(shared),
            "snippets_scanned": len(snippets),
        },
    }
