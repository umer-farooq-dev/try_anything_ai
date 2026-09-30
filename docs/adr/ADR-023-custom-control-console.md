# ADR-023: Custom control console (Rizz) replaces Django admin

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)
- **Supersedes:** "Django admin + ops dashboards" in `01` §1/§5, `05` §2.13 note, `08` §7, roadmap v2 Phase 1 "Django admin shell"

## Context
The product is controlled entirely by staff through an admin surface. The founder supplied the Rizz admin
template (`AdminDashboard/`), and it is already integrated in the existing code at `/control/`. The stock
Django admin must not be the product's admin.

## Decision
- One custom staff console, the **control console**, served by the Django app `control` at `/control/`.
  It uses the supplied Rizz design (layout, sidebar, cards, tables, light/dark switch) with templates under
  `templates/control/` and assets under `static/control/`. Template demo pages, demo data and fake widgets
  are never shipped. The console itself is translated like the website (ADR-025/026).
- `django.contrib.admin` is **not installed and not mounted**. `/admin/` returns 404. No app has `admin.py`.
- Everything the business configures is done in the control console: brands, categories, products, sources and
  policies, assets and reviews, plans/prices/entitlements, gateways, users/sessions/overrides, partners,
  languages/translations, currencies/rates, site settings, feature switches.
- **Nothing business-related is hardcoded.** Texts (UI, catalog, pages, emails), languages, currencies,
  countries, shipping rules, brands/categories, plans/prices/limits/trials/access, sources and schedules,
  thresholds, homepage merchandising and feature switches live in the database and are edited here.
  Only infrastructure and security constants (throttle rates, token TTLs, upload limits, crypto settings) stay
  in settings/env, because changing them is an engineering decision.
- `control` owns **views, forms and templates only** (plus saved filters). Every write calls the owning app's
  `services.py`; every read calls its `selectors.py`. No ORM writes in control views (same layering as `13` §2).
- Access: staff login → mandatory TOTP MFA (ADR-004) → role check per `09` §3 on every view and every action.
  Menu items are hidden when the role lacks the permission; the server still enforces it.
- Sensitive actions (policy approve, plan publish, gateway config, default language/currency change, refunds
  above threshold) require re-authentication within 10 minutes; they are listed in `09` §3.
- Every staff write records an `AuditEvent`. Control responses are `Cache-Control: private, no-store`.
- Forms are server-rendered; HTMX is allowed for partial updates. 3D preview uses `<model-viewer>`.
- `/api/v1/admin/...` endpoints (`05` §2.13) are built only when a non-browser client needs them; the console
  calls services directly, never its own HTTP API.

## Consequences
+ One consistent, branded admin with explicit, testable permissions. - Every model needs control screens
(more UI work than Django admin); each phase lists them as tasks.

## Alternatives considered
Stock Django admin (rejected by founder: not the product admin, weak for role-scoped workflows).
Separate admin SPA (rejected: second frontend, duplicate auth).
