# Phase 4 — Brand-first website/PWA, affiliate journey & legal pages

| Field | Value |
|---|---|
| Release | R1 |
| Effort | 3–4 weeks |
| Depends on | Phase 3 |
| Docs to read | 05 §2.5/2.11/2.12, 07 F1/F8, 08, 09 §4, ADR-003/019 |

## Goal
Guests on mobile/desktop browse Brand → Category → New arrivals → PDP (with colors) and leave via a safe tracked link.

## Out of scope
- Try-on engine (Phase 7/8) — only CTA placeholders driven by `tryon.mode`. - Plans UI (Phase 5).

## Tasks
| ID | Task |
|---|---|
| P4-T01 | Pixio layout and navigation for all pages in `08` §3; dark/light if Pixio supports it; `dir` from active language. *Done (catalog pages): header nav Home / Brands / New arrivals + search, Pixio shop cards; `dir` from the language (existing base). Merchant images load from their CDN (CSP `img-src https:`, `referrerpolicy="no-referrer"`, docs/09).* |
| P4-T02 | Home, Brands A–Z, Brand page, brand-category listing (`?view=new`), cross-brand category listing, search. *Done: `apps/website/catalog.py` renders from the catalog selectors (viewer language + country, like the API): home (hero from the newest product, category tiles, featured brands, new arrivals), `/brands/` (letter, tier, search), `/brands/<brand>/` (category chips with per-country counts, new arrivals, empty-state text), `/brands/<brand>/<path>/` and `/c/<path>/` (filters in the URL: q, colour, gender, sort, in stock; page numbers until T03's load-more), `/search/`.* |
| P4-T03 | Filters/sort in URL, cursor infinite scroll, skeletons. *Done: listings page with the API's cursor (`?cursor=`, docs/05 §1.4) so filters and position stay in the URL; "Load more" (`static/storefront/js/listing.js`) fetches the next page as an HTML fragment (`X-Fragment: listing`) and appends it with skeleton cards while loading; without JavaScript the link opens the next page normally.* |
| P4-T04 | PDP: gallery, color swatches (switch gallery + variant), sizes, price + checked-at + notice, try-on CTA per mode (disabled placeholder), Buy button, affiliate disclosure. *Done: `/p/<slug>/` gallery with thumbnails, colour swatches switch to the variant's image (`static/storefront/js/pdp.js`, no reload), sizes, price + compare-at + checked-at + price notice, try-on placeholder when the mode is not NONE, affiliate disclosure. Unavailable in the viewer's country → not-available page with 404; merged product → 301 to the kept one. The Buy button links the merchant page directly until P4-T05 adds the signed `/r/` redirect.* |
| P4-T05 | Affiliate: token minting in PDP serializer, `GET /r/{token}`, AffiliateClick, redirect-error page. *Done: new `affiliate` app — `services.mint` (signed `{offer, token id, context}`, 24 h), `follow` checks signature/age, offer still published, https destination on the source's allowed domains, ships to the viewer's country; records `AffiliateClick` (subject HMAC with a monthly salt, once per token and viewer) and 302s with `Referrer-Policy: no-referrer`; anything else → `/redirect-error/` (410). 60 redirects/min per IP prefix. The API's `buy.redirect_url` comes through the `catalog.links` hook (catalog never imports affiliate); the website Buy button uses the same link. Conversions arrive with an affiliate network integration.* |
| P4-T06 | Analytics queue + `POST /events/batch` + Event model + allowlists. *Done: new `analytics` app — `Event` (docs/04 §11, unique client `event_id`), `schemas.py` allowed keys per name (unknown keys, long strings and nested values dropped; search text never stored), `POST /api/v1/events/batch` (≤ 50, 120/min per IP prefix, 202 `{accepted}`), subject stored only as the monthly-salted HMAC (`core.subjects.subject_hash`, shared with affiliate clicks). Without an up-to-date ANALYTICS consent only TRYON_QUALITY/OUTBOUND_CLICK are kept — enforced server-side. Website `static/storefront/js/analytics.js` queues page events from `<body data-event>` (PAGE/BRAND/CATEGORY/PDP_VIEW, SEARCH) and Buy clicks, sends with `keepalive` on hide. Retention purge (13 months, docs/09) is added with partitioning.* |
| P4-T07 | Content pages (legal, info, `/bot`) rendered from ContentPage in the viewer language; cookie/analytics consent banner. *Done: `/pages/<slug>/` and `/bot/` (slug `bot`) in the viewer's language; footer lists every PUBLISHED page (admin decides which by publishing them in Content → Pages); `GET /api/v1/pages` (published pages as {slug, title}) and `GET /api/v1/pages/{slug}` for the app; `manage.py seed_content_pages` creates the fixed pages as drafts (never overwrites). Analytics banner shows while an ANALYTICS policy version is published and the viewer has not answered it; Allow / Essential only both append a ConsentRecord (`static/storefront/js/cookies.js`); "Learn more" links the `cookies` page when it is published. All texts are translation keys `site.cookies.*`.* |
| P4-T08 | PWA manifest, SEO metadata, canonical, sitemap (brands, categories, products), robots. *Done: `apps/website/seo.py` — `/robots.txt` (control, accounts, API, `/r/`, search disallowed; sitemap link), `/sitemap.xml` index → `/sitemap-<lang>.xml` per enabled language (home, brands, active categories, published products, `lastmod`; ≤ 45 000 products per file), `/manifest.webmanifest` (name/description from translation keys, 192/512 maskable icons from the brand ring). Pages carry `og:*` + `twitter:card` (PDP: product type, first image), `meta robots` (search results `noindex,follow`), theme colour, apple-touch-icon. No service worker yet (offline is not in scope).* |
| P4-T09 | Control: homepage merchandising (SiteSetting.homepage_config); affiliate click report. *Done: Catalog → Home page (`catalog.change_homepage`: Product Admin, Super Admin) — show/hide category tiles, featured brands, new arrivals; number of new arrivals; hero product by slug (else newest); up to 3 banners (title, text, link = site path or https, image = https), audited `homepage.updated`; website home and `GET /home` (`hero`, hidden sections empty) both follow it. Featured brands and their order stay on each brand. Reports → Affiliate clicks (`affiliate.view_affiliateclick`: Partner Manager, Super Admin) — total, distinct viewers, per brand / shop domain / country / day for 7, 30 or 90 days.* |
| P4-T11 | Money display on every card/PDP: original currency + optional "approx." estimate in display currency (ADR-025). *Done: cards and PDP use `{% money %}` (P1-T13 `format_money`): original price always, "approx." only with a fresh, enabled rate (`test_P4_T11_pdp_shows_original_price_and_approx_only_with_a_fresh_rate`).* |
| P4-T12 | Language URL prefixes (`/<lang>/...`), language switcher keeps the page, `hreflang` + canonical, sitemap per language (ADR-026). *Done: prefixes, switcher and canonical/hreflang from P1-T08 cover every catalog page (`test_P4_T12_language_prefixed_pdp_has_lang_and_every_hreflang`); sitemap per language in P4-T08.* |
| P4-T13 | Country switcher, "choose your country" banner, `not-available` 404 page, brand page empty-state per country (ADR-027). *Done: header switcher (P1-T08); a "choose your country" bar at the top of the header while no country is known (geo header, cookie or account), saved like the switcher; not-available 404 and brand empty-state from P4-T02/T04.* |
| P4-T10 | k6 catalog load script; Playwright suite. *Done: `infra/k6/catalog.js` (50 RPS constant arrival, p95 < 500 ms, lists < 300 ms; staging only). `backend/e2e/test_phase4_journey.py`: browse → colour → Buy on mobile and desktop viewports (Chromium), and the country switch. Merchant images come from a Playwright route; the merchant page itself is never loaded (the 302 target is checked).* |

## Acceptance criteria (Given / When / Then → automated test per line unless marked MANUAL)
- E2E (mobile + desktop): home → brand → category → new arrivals → PDP → select color → gallery changes → Buy → redirected to allowlisted domain; AffiliateClick recorded.
- Given tampered or expired token, then redirect to /redirect-error and no click stored.
- Given offer URL domain not in source.allowed_domains, then redirect refused.
- Given no analytics consent, then only essential events sent.
- Given PDP load, then camera is never requested.
- Given display currency EUR and an offer in USD with a fresh USD→EUR rate, then PDP shows the USD price and an "approx." EUR estimate; with a stale rate, only the USD price.
- Given the same page in two languages/currencies/countries, then cached responses never mix.
- Given `/fr/p/<slug>/`, then all UI, product and page text is French where published (fallback otherwise), `<html lang="fr">`, and `hreflang` links list every enabled language.
- E2E: switch country to one where a product does not ship → it disappears from listings; its PDP shows "not available in your country" (404); the brand page still opens.
- Lighthouse mobile: accessibility ≥ 95, SEO ≥ 95; no critical axe violations.
- k6: catalog p95 < 500 ms at 50 RPS on staging dataset.

## Exit gate
Journey passes on supported browser matrix; legal pages live; affiliate attribution correct.
