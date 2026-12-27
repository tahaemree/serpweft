"""Offline tests for gsc_frameworks.frameworks()."""

import unittest

import gsc_frameworks as fw
import gsc_ops


class FrameworksTest(unittest.TestCase):
    def test_next_metadata_layout_middleware_and_compat(self):
        pages = {
            "https://example.org/news": "news.html",
            "https://example.org/news/a": "news-a.html",
            "https://example.org/about": "about.html",
            "https://example.org/posts/hi": "hi.html",
        }
        data = dict(
            framework="next",
            files=[
                "app/layout.tsx",
                "app/news/layout.tsx",
                "app/news/page.tsx",
                "app/news/a/page.tsx",
                "app/(marketing)/about/page.tsx",
                "app/posts/[slug]/page.tsx",
                "middleware.ts",
            ],
            pages=pages,
            manifest={"https://example.org/news": "app/news/page.tsx"},
            snippets={
                "app/layout.tsx": "export const metadata = { title: 'Site' };",
                "app/news/page.tsx": "export async function generateMetadata() { return { robots: 'noindex' }; }",
                "middleware.ts": "export const config = { matcher: ['/news/:path*'] }; NextResponse.redirect('/');",
            },
        )
        base = gsc_ops.routes({k: data[k] for k in ("framework", "files", "pages", "manifest")})
        res = fw.frameworks(data)
        for key in ("by_url", "sources", "unknown"):
            self.assertEqual(res[key], base[key])
        self.assertEqual(res["verified"], {"https://example.org/news": "app/news/page.tsx"})
        self.assertEqual(res["candidates"]["https://example.org/news/a"]["reason"], "convention")
        self.assertEqual(
            res["candidates"]["https://example.org/about"],
            {"file": "app/(marketing)/about/page.tsx", "reason": "next_route_group"},
        )
        self.assertEqual(res["routes"]["https://example.org/posts/hi"]["status"], "unknown")
        self.assertIn("app/posts/[slug]/page.tsx", res["dynamic_paths"])
        self.assertEqual(res["shared_templates"]["app/news/layout.tsx"]["affected_count"], 2)
        self.assertEqual(res["shared_templates"]["app/news/layout.tsx"]["sibling_count"], 1)
        self.assertEqual(res["shared_templates"]["app/layout.tsx"]["affected_count"], 4)
        self.assertIn("dynamic_metadata", res["signals"]["app/news/page.tsx"])
        self.assertIn("middleware_matcher", res["signals"]["middleware.ts"])
        self.assertTrue(
            {
                "verify_indexing_directives",
                "review_middleware_redirects_and_headers",
                "explicit_manifest_for_dynamic_routes",
            }
            <= set(res["checks"])
        )

    def test_nuxt_use_head_and_seo_meta(self):
        res = fw.frameworks(
            dict(
                framework="nuxt",
                files=["app.vue", "layouts/blog.vue", "pages/post.vue", "pages/[slug].vue"],
                pages={"https://example.org/post": "post.html", "https://example.org/x": "x.html"},
                snippets={
                    "pages/post.vue": "definePageMeta({ layout: 'blog' }); useHead({ title: 'Hi' }); useSeoMeta({ description: 'D' });"
                },
            )
        )
        self.assertEqual(
            res["shared_templates"]["layouts/blog.vue"]["affected_urls"], ["https://example.org/post"]
        )
        self.assertEqual(res["routes"]["https://example.org/x"]["status"], "unknown")
        self.assertIn("pages/[slug].vue", res["dynamic_paths"])
        self.assertTrue({"use_head", "use_seo_meta"} <= set(res["signals"]["pages/post.vue"]))
        self.assertIn("review_dynamic_metadata", res["checks"])

    def test_react_router_and_helmet(self):
        res = fw.frameworks(
            dict(
                framework="react",
                files=["index.html", "src/App.tsx"],
                pages={
                    "https://example.org/about": "about.html",
                    "https://example.org/user/1": "u1.html",
                },
                snippets={
                    "src/App.tsx": "<Helmet><title>A</title></Helmet><Route path='/about' /><Route path='/user/:id' />"
                },
            )
        )
        self.assertEqual(
            res["candidates"]["https://example.org/about"],
            {"file": "src/App.tsx", "reason": "react_router_static_path"},
        )
        self.assertEqual(res["routes"]["https://example.org/user/1"]["status"], "unknown")
        self.assertIn("src/App.tsx:/user/:id", res["dynamic_paths"])
        self.assertIn("helmet", res["signals"]["src/App.tsx"])
        self.assertIn("spa_shell_requires_rendered_snapshots", res["checks"])

    def test_astro_layouts(self):
        res = fw.frameworks(
            dict(
                framework="astro",
                files=["src/layouts/Base.astro", "src/pages/index.astro", "src/pages/about.astro"],
                pages={"https://example.org/": "index.html", "https://example.org/about": "about.html"},
                snippets={
                    "src/pages/index.astro": "import Base from '../layouts/Base.astro';",
                    "src/pages/about.astro": "import Base from '../layouts/Base.astro';",
                },
            )
        )
        tpl = res["shared_templates"]["src/layouts/Base.astro"]
        self.assertEqual((tpl["affected_count"], tpl["sibling_count"]), (2, 1))
        self.assertEqual(res["routes"]["https://example.org/"]["shared_sibling_count"], 1)

    def test_laravel_route_view_and_extends(self):
        res = fw.frameworks(
            dict(
                framework="laravel",
                files=[
                    "routes/web.php",
                    "resources/views/layouts/app.blade.php",
                    "resources/views/pages/about.blade.php",
                ],
                pages={"https://example.org/about": "about.html", "https://example.org/p/1": "p1.html"},
                snippets={
                    "routes/web.php": "Route::view('/about', 'pages.about'); Route::get('/p/{id}', fn() => view('pages.about'));",
                    "resources/views/pages/about.blade.php": "@extends('layouts.app')<link rel='canonical' href='/about'>",
                },
            )
        )
        self.assertEqual(
            res["candidates"]["https://example.org/about"],
            {"file": "resources/views/pages/about.blade.php", "reason": "laravel_route_view"},
        )
        self.assertEqual(res["routes"]["https://example.org/p/1"]["status"], "unknown")
        self.assertIn("routes/web.php:/p/{id}", res["dynamic_paths"])
        self.assertEqual(
            res["shared_templates"]["resources/views/layouts/app.blade.php"]["affected_urls"],
            ["https://example.org/about"],
        )
        self.assertIn("verify_canonical_tags", res["checks"])

    def test_wordpress_ambiguous_flutter_and_validation(self):
        wp = fw.frameworks(
            dict(
                framework="wordpress",
                files=[
                    "theme/header.php",
                    "theme/front-page.php",
                    "a/page-about.php",
                    "b/page-about.php",
                ],
                pages={"https://example.org/": "index.html", "https://example.org/about": "about.html"},
                snippets={
                    "theme/front-page.php": "get_header(); wp_head(); add_rewrite_rule('^x', 'y');"
                },
            )
        )
        self.assertEqual(wp["candidates"]["https://example.org/"]["reason"], "wordpress_front_page")
        self.assertEqual(wp["routes"]["https://example.org/about"]["status"], "ambiguous")
        self.assertEqual(wp["shared_templates"]["theme/header.php"]["affected_count"], 2)
        self.assertTrue(
            {"resolve_ambiguous_routes", "verify_wordpress_seo_plugins_and_rewrites"}
            <= set(wp["checks"])
        )

        fl = fw.frameworks(
            dict(
                framework="flutter",
                files=["web/index.html", "lib/main.dart"],
                pages={"https://example.org/": "index.html", "https://example.org/help": "help.html"},
                snippets={
                    "web/index.html": "<base href='/'><script src='flutter_bootstrap.js'></script>",
                    "lib/main.dart": "GoRoute(path: '/help'); GoRoute(path: '/item/:id');",
                },
            )
        )
        self.assertEqual(fl["candidates"]["https://example.org/help"]["reason"], "flutter_static_route")
        self.assertEqual(fl["shared_templates"]["web/index.html"]["sibling_count"], 1)
        self.assertIn("lib/main.dart:/item/:id", fl["dynamic_paths"])
        self.assertIn("verify_flutter_base_href", fl["checks"])

        bad = dict(
            framework="next", files=["app/page.tsx"], pages={"https://example.org/": "index.html"}
        )
        for case in (
            dict(bad, files=["../secret.ts"]),
            dict(bad, files=["a//b.ts"]),
            dict(bad, snippets={"missing.ts": "x"}),
            dict(bad, snippets={"app/page.tsx": "x" * 16_001}),
            dict(bad, pages={"https://example.org/?q=1": "index.html"}),
        ):
            with self.assertRaises(ValueError):
                fw.frameworks(case)
