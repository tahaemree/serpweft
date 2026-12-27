# Framework route, template, and snippet analysis

`gsc_frameworks.frameworks(data)` deepens `gsc_ops.routes(data)` as a pure, offline function using only explicit supplied tracked file lists and bounded source snippets keyed by repository-relative filename. It never reads from disk, imports project modules, executes repository code, or makes network requests.

Run the analysis from a trusted checkout.

```sh
serpweft-ops frameworks input.json > routes.json
```

The output preserves `by_url`, `sources`, and `unknown` identically to `gsc_ops.routes(data)`, so it remains directly compatible with `SERPWEFT_ROUTES` in the MCP server.

## Input format

```json
{
  "framework": "next",
  "files": [
    "app/layout.tsx",
    "app/news/page.tsx",
    "middleware.ts"
  ],
  "pages": {
    "https://example.org/news": "news.html"
  },
  "manifest": {
    "https://example.org/news": "app/news/page.tsx"
  },
  "snippets": {
    "app/layout.tsx": "export const metadata = { title: 'Site' };",
    "app/news/page.tsx": "export async function generateMetadata() { return {}; }",
    "middleware.ts": "export const config = { matcher: ['/news'] };"
  }
}
```

Validation rules:

- `framework` must be one of `next`, `nuxt`, `astro`, `react`, `laravel`, `wordpress`, `flutter`.
- `files` accepts up to 10,000 safe repository-relative paths matching `[\w./\[\]()-]{1,300}` with no leading/trailing `/` and no empty, `.`, or `..` segments.
- `pages` accepts up to 10,000 HTTP/HTTPS URLs without query strings, fragments, usernames, passwords, or control characters, mapped to unique non-empty relative build paths.
- `manifest` is optional and maps exact URLs to tracked paths present in `files`. Only manifest entries are classified as `verified`.
- `snippets` is optional, keyed strictly by filenames already present in `files`, with at most 200 entries, 16,000 characters per snippet, 512,000 characters total, and no null bytes.

## Supported framework signals

| Framework | Static route & template hints | Bounded snippet signals |
| --- | --- | --- |
| `next` | `app/` and `src/app/` `page.*`, route-group `(group)` candidates, `layout.*`, `pages/_app.*`, `pages/_document.*`, `middleware.*`, `robots`/`sitemap`/`metadata` files | `export const metadata`, `generateMetadata`, `NextResponse.redirect`/`rewrite`, `matcher`, `X-Robots-Tag`, `canonical`, `noindex` |
| `nuxt` | `pages/*.vue`, `app.vue`, `error.vue`, `nuxt.config.*`, `layouts/*.vue`, `middleware/*` | `useHead`, `useSeoMeta`/`useServerSeoMeta`, `definePageMeta`, `routeRules`, literal `layout`/`middleware` references |
| `react` | `index.html`, `public/index.html`, `src/{App,main,router,routes}.*` | React Router static `<Route path="/...">` / `path: "/..."`, `Helmet`/`react-helmet`, meta description, `<Navigate` |
| `astro` | `src/pages/*.astro`, `src/layouts/*.astro`, `astro.config.*`, `src/middleware.*` | `.astro` layout imports mapped to tracked `src/layouts/` files, `<slot`, `<title`/description |
| `laravel` | `routes/web.php`, `resources/views/layouts/*.blade.php`, `resources/views/components/layout*.blade.php` | `Route::view('/path', 'view.name')`, simple `Route::get('/path', fn () => view('...'))`, `@extends('...')`, `Route::redirect` |
| `wordpress` | `front-page.php`, `page-<slug>.php`, shared `header`/`footer`/`functions`/`index`/`page`/`single`/`archive.php` | `Template Name:`, `get_header`/`get_footer` (including named variants), `get_template_part`, `wp_head`, `title-tag`, SEO plugin hooks, `add_rewrite_rule` |
| `flutter` | `web/index.html`, `index.html`, `web/manifest.json`, `lib/main.dart` | `<base href=`, `flutter_bootstrap.js`/`main.dart.js`, `GoRoute`/`MaterialApp`, `usePathUrlStrategy`, static `path: '/...'` routes |

## Output structure

- `by_url`, `sources`, `unknown`: unchanged from `gsc_ops.routes(data)` for MCP compatibility.
- `verified`: URLs backed by explicit `manifest` entries only.
- `candidates`: unverified URLs with a single static convention, route-group, template, or snippet match (`{"file": ..., "reason": ...}`).
- `routes`: per-URL detail with `status` (`verified`, `candidate`, `ambiguous`, `unknown`), `file`, `reason`, `shared_files`, `sibling_count` (other URLs mapped to the same file), `shared_sibling_count` (other URLs affected by the same shared templates), `signals`, and `checks`.
- `shared_templates`: per-template `role`, `scope` (`global`, `prefix`, `referenced`, `unreferenced`), `signals`, `affected_urls`, `affected_count`, and `sibling_count`.
- `dynamic_paths`: dynamic files (`[slug]`, `[...slug]`, `[[...slug]]`, intercepting routes) and dynamic route patterns (`:id`, `*`, `{slug}`) recorded without guessing concrete URLs.
- `signals`: detected tags per tracked filename from supplied snippets.
- `checks`: conservative follow-up checks covering candidate verification, ambiguous routes, dynamic routes, shared template siblings, middleware/redirects, indexing/canonical tags, dynamic metadata, and SPA rendering.
- `summary`: aggregate counts of URLs, statuses, shared templates, and scanned snippets.

## Limitations

- Pattern matching is intentionally conservative and lexical. It does not build an AST, execute JavaScript/TypeScript/PHP/Dart, resolve arbitrary imports, expand runtime routers, or evaluate Next.js middleware matchers.
- Dynamic paths (such as `[slug]`, `:id`, `*`, and `{param}`) are never guessed. Supply explicit full-URL entries in `manifest` for concrete dynamic and localized routes.
- Route candidates inferred only from snippets or non-manifest conventions appear in `candidates` and `routes`, not in `verified`, and snippet-only hints do not override `gsc_ops.routes()` output in `by_url`.
- `sibling_count` and `shared_templates[].affected_urls` cover only URLs included in `pages`.
- Unreferenced layouts or templates without snippet evidence are marked `unreferenced` with empty `affected_urls` rather than assumed to affect every route.
