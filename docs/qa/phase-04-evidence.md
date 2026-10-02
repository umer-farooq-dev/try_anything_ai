# Phase 4 — evidence and gate record

| Field | Value |
|---|---|
| Decision | Automated items PASS; **GO pending** the founder's manual items below (legal text, Lighthouse, staging k6) |
| Reviewed by | Claude Code, 2026-10-02 |
| Commits | `640d8c4` (P4-T01/T02/T04) … `e5ec138` (P4-T06/T07) … this file's commit (P4-T08–T13, T10) |

## Exit gate (phase-04.md)
| Gate item | Result |
|---|---|
| Journey passes on supported browser matrix | PASS (Chromium, mobile 390×844 and desktop 1366×900): `test_P4_E2E_browse_to_buy[*]`. CI runs Chromium only; Safari/Firefox are MANUAL before launch |
| Legal pages live | MANUAL: `manage.py seed_content_pages` creates terms, privacy, cookies, affiliate-disclosure, refund and bot as DRAFT. The founder or legal reviewer replaces the starter text in Content → Pages and publishes. Then the footer lists them and `/bot/` opens |
| Affiliate attribution correct | PASS: `test_P4_T05_buy_link_redirects_to_an_allowed_shop_and_records_one_click`, journey E2E (one AffiliateClick, 302 to the offer URL), and the console report `test_P4_T09_click_report_counts_per_brand_and_domain` |

## Acceptance criteria → tests
| Criterion | Test |
|---|---|
| E2E home → brand → category → new arrivals → PDP → colour → gallery → Buy → allowlisted domain; click recorded | `e2e/test_phase4_journey.py::test_P4_E2E_browse_to_buy` (mobile + desktop) |
| Tampered or expired token → /redirect-error, no click | `test_P4_T05_tampered_or_expired_tokens_go_to_the_error_page` |
| Offer domain not in allowed_domains → refused | `test_P4_T05_destination_outside_the_allowed_domains_is_refused` |
| No analytics consent → only essential events | `test_P4_T06_without_consent_only_essential_events_are_kept` (server side) and `analytics.js` (client side) |
| PDP load never requests the camera | `test_P4_T04_product_page_and_its_country_and_merge_rules` (`getUserMedia` absent) |
| USD offer, EUR display: fresh rate → approx.; stale → original only | `test_P4_T11_pdp_shows_original_price_and_approx_only_with_a_fresh_rate` (EUR offer, USD display, same rule) |
| Cached responses never mix language/currency/country | API: `Vary: Cookie, Accept-Language` (+ geo header) on catalog responses (P3-T10 tests); website pages are not shared-cached |
| `/fr/p/<slug>/` → French, `<html lang="fr">`, hreflang for every language | `test_P4_T12_language_prefixed_pdp_has_lang_and_every_hreflang`, `test_P1_T08_enabled_language_prefix_serves_translated_page` |
| Country switch → product hidden, its PDP 404 "not available", brand page opens | `e2e/test_phase4_journey.py::test_P4_E2E_country_switch_hides_products_that_do_not_ship` |
| Lighthouse mobile a11y ≥ 95, SEO ≥ 95; no critical axe violations | MANUAL (needs a deployed URL) |
| k6 p95 < 500 ms at 50 RPS | MANUAL on staging: `k6 run -e BASE_URL=… infra/k6/catalog.js` |
