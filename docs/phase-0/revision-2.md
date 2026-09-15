# Roadmap revision 2 - owner decisions, 2026-09-16

This document supersedes conflicting scope and gate statements in Phase 0 v1,
including README.md, architecture.md, gate.md and the original roadmap PDF.

## Confirmed implementation direction

- Existing Django + DRF backend, supplied Rizz custom admin and Pixio website.
- No Next.js rebuild; no stock Django admin as the product control panel.
- Custom admin at /control/ with explicit routes, roles, MFA and audited changes.
  Remove the existing admin.site route during integration after replacement tests.
- Default language English (en); default currency US dollar (USD), symbol $.
- Admin can add, edit, activate and translate languages without a deployment.
- Admin can manage multiple currencies, display defaults and explicit rates.
- Business registration, country eligibility and merchant selection are deferred
  operational items, not software-development gates. Use synthetic fixtures until
  real integrations are configured. They do not imply permission to publish data.
- Each phase ends with tests and local commit; no automatic push.

## Template inspection

Rizz source: AdminDashboard/admindashboard. 92 pages in rizz/templates/pages;
base.html, components, Bootstrap assets, SCSS/Gulp tooling. Its dependency file
pins Django 4.2.13 and Pillow 10.3.0. package.json targets Node 20. pages/urls.py
imports from pages.views rather than rizz.pages.views; adapt imports when merging.
Page views use login_required but no staff/role checks. Dynamic template routes
must be replaced by explicit authorized views. Charts and tables are demos.

Pixio source: FrontendWebsite/frontend. 158 HTML templates including partials;
catalog, product details, account layouts and alternate home pages. Dependencies
pin Django 5.0 and Pillow 10.0.0. pixio/models.py has no business models; views
mostly render static templates. Layout uses dz_array and custom_tags, which must
be ported deliberately. html lang is hardcoded en. Cart/order/refund demos do not
establish a commerce backend; adapt to affiliate redirects and SaaS billing.

Verdict: useful UI foundations, not production-ready systems. Static source
inspection completed; original projects were not installed or browser-tested.
Keep current backend dependency baseline. Do not import bundled databases,
settings, secrets or old auth models. Namespace templates/static as control and
storefront; avoid duplicate Bootstrap/plugin initialization. Verify each imported
page's static links, routes, mobile layout, keyboard behavior and API states.
Template files identify commercial vendors; user-supplied theme licensing is
distinct from the free/open-source application libraries requirement.

## Language design

Language(code unique, native_name, display_name, direction LTR/RTL, enabled,
is_default). Seed English. TranslationKey(namespace,key,English source) and
Translation(language,key,value,status) with uniqueness and versioned publish.
Product/category/brand content translations use explicit per-locale records.
Add-language creates the locale, not automatic translations. Missing strings
fall back to English; placeholders/plural forms validated before publication.
Translation import/export, preview, coverage report and cache invalidation are
custom-admin actions. User preference overrides cookie; English is final fallback.
Return locale/direction in bootstrap API. Avoid hardcoded LANGUAGES as the sole
registry: database-backed UI translations enable additions without deployment.
Audit updates, prevent deleting default language, sanitize rich content, and test
RTL layout and stored-XSS cases. Translation keys never become executable code.

## Currency design

Currency(code unique, symbol, name, minor_units, enabled, is_default,
symbol_position). Seed USD/$, preserve unique default transactionally. Rate
records have base/quote, Decimal rate, source, effective_at and updated_by.
Admin can enter rates; no external rate provider chosen. Reject nonpositive,
missing or stale rates; show original offer currency rather than fake conversion.
Display conversions are estimates with timestamps. Never total mixed currencies.
PlanPrice remains explicitly priced per currency, and invoice/payment currency
is immutable. A currency being enabled does not prove a gateway supports it.
Changing display default never rewrites invoices. Test rounding, zero/three-decimal
currencies, stale-rate fallback, permissions and concurrent default changes.

## Revised phase map and tests

0: Supplied-theme audit, revised scope, API/data contracts and AR lab. Technical
review gate; external commercial decisions deferred. Camera benchmarks remain
required before enabling production AR in Phase 6.

1: Integrate Rizz/Pixio shells in current Django project; replace stock admin route;
namespaced assets; locale/currency tables, English/USD seeds; bootstrap/settings
API; OpenAPI, CI, PostgreSQL/Redis/storage health, trace logs and rollback.
Gate: clean startup, templates render, API contract tests, idempotent seeds,
default constraints and no exposed stock admin. New admin pages initially locked.

2: Custom admin login/MFA, role matrix, sessions, email/Google account flows,
consent/export/delete; language editor, translation publishing, currency/rate
screens with audit and permission enforcement. Gate: CSRF, role/ownership, MFA,
English fallback, RTL, translation-XSS, default/rate concurrency tests.

3: Catalog/brand/source/product/variant/offer/media/asset models, localized
content editor, import adapters, source permissions, dedupe, freshness, QA,
calibration and rollback. Gate: synthetic fixtures import idempotently; production
source activation explicitly controlled; original offer currency preserved.

4: Pixio home/list/detail/search/filter/compare and responsive PWA; locale and
currency selectors; safe affiliate redirect and analytics consent. Replace demo
checkout/order assumptions. Gate: browse-to-merchant E2E, mobile/RTL/accessibility,
stale conversion fallback, cache separation by locale/currency and SEO.

5: Custom admin plans/prices/entitlements/quotas/gateway configuration; versioned
per-currency PlanPrice, provider-neutral checkout/webhooks, invoices, reconciliation,
user dashboard, refunds/dunning/cancellation. Gate: mock/sandbox lifecycle,
duplicate/out-of-order events, quota races and invoice-currency immutability.

6: Glasses live AR, calibrated approved GLB, camera consent and fallback, worker
tracking, asset budgets. Gate: supported-device alignment/FPS/startup/privacy
evidence; no claim of fit from an uncalibrated prototype.

7: Watch/accessory AR, hand tracking, asset QA/version rollback and admin preview.
Gate: second-category device/pose/occlusion quality and fallback tests.

8: Favorites, saved looks, explainable recommendations, privacy-safe analytics,
affiliate reporting and custom-admin dashboards. Gate: ownership, deletion,
ranking relevance and localized/currency-aware presentation.

9: Clothing photo VTON beta: provider interface, safe private uploads, async jobs,
quota reserve/commit/release, retention and moderation. Gate: model license,
quality, privacy and measured GPU latency/cost before activation.

10: Production hardening: load, backup restore, security, CI release/rollback,
observability, accessibility and translation completeness. Gate: measured SLOs,
no critical security failures and staged launch approval. Mobile remains deferred.

## Immediate next implementation

Phase 1 integrates both supplied designs and builds the shared localization and
currency foundation. Full management workflows follow in Phase 2. Original PDFs
remain reference documents; this revision wins wherever scope/gates conflict.
