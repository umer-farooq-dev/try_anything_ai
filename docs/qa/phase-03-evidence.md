# Phase 3 — evidence and gate record

| Field | Value |
|---|---|
| Decision | **GO** to start Phase 4 (founder, 2026-10-02: "P3-T17, P3-T18, exit gate — yh 3no complete kro") |
| Reviewed by | Claude Code, 2026-10-02 |
| Commits | `731ddea` (P3-T01) … P3-T17/T18 and this gate in the commit that adds this file |
| Open | P3-T13 "1 real allowed source": sources exist for 11 of the founder's brands (local, OQ-7). Khaadi and Sapphire need a site spider (Salesforce Commerce). Metro Shoes did not answer our bot, so its address must be confirmed |

## Exit gate (phase-03.md)
| Gate item | Result |
|---|---|
| 30–50 pilot products import idempotently | PASS: `test_phase3_exit_gate_pilot_import_is_idempotent_reconciles_and_rolls_back`. 40 products. The second run reports 40 unchanged and 0 created, and all five tables keep the same row counts |
| Totals reconcile | PASS (same test): fetched = created + updated + unchanged + dead-lettered = 40, and there are 40 products, 40 variants and 40 offers |
| Last-good rollback demonstrated | PASS (same test): a bad feed (10 prices at 1 €) is rolled back to the snapshot. The state equals the snapshot, no offer is still held, and the AuditEvent is recorded |
| Real data (MANUAL) | Local sample import on 2026-10-02 through the real path. Gul Ahmed: 7 variants. Outfitters: 13. Junaid Jamshed: 3. All prices in PKR, images classified, 8 of 9 products published. This sample found the "review before images" bug, which is fixed in `ff10c6e` |

## Acceptance criteria → tests
| Criterion | Test |
|---|---|
| Same fixture twice → created=0, no duplicates | `test_P3_T06_the_same_feed_twice_creates_nothing_new`, exit-gate test |
| Missing price → DeadLetter MISSING_PRICE, run PARTIAL | `test_P3_T06_missing_price_is_dead_lettered_and_the_rest_imported` |
| No approved policy → no HTTP request | `test_P3_T06_without_an_approved_policy_no_request_is_made` |
| price_minutes=5 → validation error | `test_P3_T02_schedule_price_minutes_5_is_a_validation_error` |
| 25 % 429 → PAUSED + alert | `test_P3_T08_a_quarter_of_requests_refused_pauses_the_source` |
| Offer older than stale_after_hours → stale, product not listed | `test_P3_T08_stale_offers_hide_the_product_and_fresh_ones_bring_it_back` |
| Quality below threshold → REVIEW with reasons | `test_P3_T08_quality_decides_publish_or_review` |
| "52□18-145" → 52 / 18 / 145 mm | `test_P3_T03_eyewear_size_text_gives_lens_bridge_temple` |
| TAKEN_DOWN source → all products ARCHIVED in the task run | `test_P3_T11_taken_down_source_archives_all_products_within_the_task_run` |
| `/brands/{slug}/new-arrivals` → recent PUBLISHED, newest first | `test_P3_T10_brand_new_arrivals_only_recent_published_newest_first` |
| `/products` ≤ 6 queries | `test_P3_T10_product_list_is_paginated_cached_and_cheap` |
| Ships only to US, viewer DE → hidden, PDP 404, brand listed | `test_P3_T15_unavailable_product_is_hidden_everywhere_but_its_brand_is_not` |
| Unknown viewer country → no filtering | `test_P3_T15_unknown_viewer_country_filters_nothing` |
| Bad run, then rollback → snapshot state + AuditEvent | `test_P3_T16_rollback_after_a_bad_run_restores_the_last_good_state` |
| Same GTIN → one OPEN candidate; after merge the old slug redirects | `test_P3_T17_same_gtin_gives_one_open_candidate`, `test_P3_T17_merge_moves_everything_and_the_old_slug_points_to_the_kept_product` (API: 404 with `details.merged_into`; the website 301 comes in Phase 4). **Favorites move to the primary once favorites exist** (engagement phase) |
| Price change above threshold → PRICE_SPIKE, offer held until acknowledged | `test_P3_T18_a_price_spike_holds_the_offer_until_acknowledged` |
| Offer `ship_countries=[DE]` on a LISTED [US] source → offer wins | `test_P3_T15_offer_override_beats_the_source_rule` |
| `?lang=fr`, PUBLISHED French title → French; only DRAFT → source | `test_P3_T14_published_french_title_is_served_and_a_draft_is_not` |
| French query matching a published French title → found | `test_P3_T14_a_french_query_finds_the_published_french_title` |

## Notes carried forward
- CDN purge on takedown waits for a CDN API (P3-T11). Cached images expire with their TTL.
- Brand bulk archive ("Archive all products") was added at the founder's request (P3-T11). It is reversible.
- Imports run in Celery workers with Beat schedules. A local machine has no Beat, so on the live server the sources import on their schedules.
