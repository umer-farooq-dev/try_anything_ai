# ADR-024: Website: server-rendered Django templates (technical boundary)

- **Status:** ACCEPTED for technical delivery; public visual design superseded by ADR-037
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)
- **Supersedes:** ADR-003 (Next.js). **Amends:** ADR-002 (no `frontend/` folder), ADR-004 (web auth views)

## Context
The founder supplied the Pixio website template (`FrontendWebsite/`) as an earlier implementation reference.
The founder decided not to use Next.js/TypeScript. The website still needs SEO, a responsive PWA and a rich
in-browser try-on engine. The final visual direction is defined by ADR-037.

## Decision
- The public website is rendered by Django (app `website`) using the original storefront design defined by
  ADR-037: templates under `templates/storefront/`, assets under `static/storefront/`. Demo shop/cart/blog
  content is never shipped.
- **One origin** `https://<domain>` serves pages, `/api/v1/`, `/control/`, `/r/{token}` and `/accounts/`.
  Session and CSRF cookies are host-only, `Secure`, `SameSite=Lax`, session cookie `HttpOnly`. No CORS for web.
- Page views are thin: they call the same `selectors`/`services` as the API and render templates. Pages never
  call the project's own HTTP API server-side. Web and API therefore return identical decisions.
- Interactive parts are small **plain JavaScript ES modules** that call `/api/v1` with the session cookie and
  the `X-CSRFToken` header: try-on engine, consent sheet, favorites/looks, filters with cursor "load more",
  VTON upload/polling, analytics queue. No React, no Next.js, no TypeScript, no client router.
- Third-party browser libraries (`three`, `@mediapipe/tasks-vision`, `<model-viewer>`) are installed at pinned
  versions with the existing Node toolchain in `ui/` and copied into `static/`; the browser loads them via an
  import map. MediaPipe model files are served from the CDN at pinned versions. A bundler is added only after
  a measured need (new ADR).
- Web authentication uses django-allauth's server-rendered views (`/accounts/...`) restyled with Pixio.
  allauth headless `app` client is reserved for the future Flutter app (ADR-004 otherwise unchanged).
- All UI strings come from the database translation catalogue (ADR-025) via a template tag; page `lang` and
  `dir` come from the active language.
- SEO: server-rendered HTML, canonical URLs, sitemap, robots, structured data. Public pages are cached per
  (path, language, currency) with the same freshness rules as the catalog API (`05` §1.7).

## Consequences
+ Uses the supplied design, one deployable, simple cookies, SEO by default. - Try-on JS is written without a
framework or type checker; it relies on JSDoc types, ESLint and Vitest unit tests (`12`).

## Alternatives considered
Next.js (ADR-003, rejected by founder). Django templates + React islands (rejected: adds a build system and a
second UI paradigm without need).
