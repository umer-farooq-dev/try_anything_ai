# Phase 10 — Saved looks, recommendations & analytics

| Field | Value |
|---|---|
| Release | R2 |
| Effort | 2–3 weeks |
| Depends on | Phase 5 |
| Docs to read | 04 §10–11, 05 §2.10–2.11 |

## Goal
Users return to products and get explainable recommendations; funnel analytics per brand available for partners.

## Out of scope
- Embeddings / collaborative filtering. - LLM stylist.

## Tasks
| ID | Task |
|---|---|
| P10-T01 | Favorites + SavedLook(+items) with subject fields; limits via entitlements |
| P10-T02 | StyleProfile + reset + personalization toggle |
| P10-T03 | Rule-based ranker: hard filters (published, in stock, not stale, plan access, not disliked) then weights preference .25, size .20, budget .15, compatibility .15, freshness .10, quality .10, popularity .05; reason codes `SAVED_SIMILAR_COLOR, IN_BUDGET, SIZE_AVAILABLE, NEW_ARRIVAL, POPULAR_IN_CATEGORY, COMPLETES_LOOK` |
| P10-T04 | Complete-look compatibility from curated attributes (occasion, formality, color families) + editorial looks in the control console |
| P10-T05 | Funnel aggregates (daily materialized table) by brand/product: views, try-on starts/renders, VTON results, saves, outbound clicks |
| P10-T06 | Website (Pixio + JS): favorites, looks builder (multi-brand), recommendations rails on home/PDP, style profile page |

## Acceptance criteria (Given / When / Then → automated test per line unless marked MANUAL)
- Given personalization disabled, then recommendations ignore behavioral signals immediately.
- Every recommendation has a reason_code and localized text.
- Given out-of-stock or stale product, then never recommended.
- Given duplicate event_id, then counted once in aggregates.
- Aggregates reconcile with AffiliateClick counts for the same day ±0.

## Exit gate
APIs stable, explanations present, privacy choices enforced, funnel reconciles.
