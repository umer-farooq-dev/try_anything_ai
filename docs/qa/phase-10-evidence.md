# Phase 10 — evidence and gate record

| Field | Value |
|---|---|
| Decision | Automated items PASS; **GO pending** turning recommendations on in the console (switch `recommendations_enabled`, off by default per docs/13 §8) once real catalog data is in |
| Reviewed by | Claude Code, 2026-10-03 |

## Exit gate (phase-10.md)
| Gate item | Result |
|---|---|
| APIs stable | PASS: /favorites, /looks, /me/style-profile(+reset), /recommendations in docs/openapi.yaml |
| Explanations present | PASS: every recommendation has reason_code + localized reason_text |
| Privacy choices enforced | PASS: personalization off → no shopper signal used, same list as an anonymous visitor |
| Funnel reconciles | PASS: outbound clicks = AffiliateClick count for the day |

## Acceptance criteria → tests (`apps/engagement/tests/test_engagement.py`)
| Criterion | Test |
|---|---|
| Personalization disabled → behavioural signals ignored immediately | `test_P10_personalization_off_ignores_behaviour_immediately` |
| Every recommendation has a reason_code and localized text | `test_P10_T03_every_recommendation_has_a_reason_and_skips_unsellable` |
| Out-of-stock or stale product never recommended | same test (out of stock, stale offer, unpublished) |
| Duplicate event_id counted once in aggregates | `test_P10_T05_funnel_dedupes_events_and_reconciles_with_clicks` |
| Aggregates reconcile with AffiliateClick ±0 | same test |

Other checks: favorites idempotent and private between guests (the Phase 2 item "guest A's favorite, guest B → 404"),
plan limits (guest signup wall), looks CRUD + item limit + ownership 404, guest → user merge, product merge moves
favorites (the Phase 3 item), style profile, editorial look → COMPLETES_LOOK, console pages, website Save / rails /
Saved page / style form, JS Save button (`ui/tests/engagement.test.js`).
