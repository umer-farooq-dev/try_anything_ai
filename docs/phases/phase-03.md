# Phase 3 — Catalog, ingestion & data quality

| Field | Value |
|---|---|
| Release | R1 |
| Effort | 3–4 weeks |
| Depends on | Phase 2 |
| Docs to read | 04 §3–4, 05 §2.5, 06 (product, source), 07 F5/F10, ADR-006/011 |

## Goal
Allowed sources import repeatably and politely into a clean catalog; only quality-approved products become public.

## Out of scope
- Web UI (Phase 4). - 3D generation (Phase 6). - Partner API migration (Phase 11).

## Tasks
| ID | Task |
|---|---|
| P3-T01 | Catalog models + control screens (Brand, Category tree, BrandCategory, Product, Variant, Offer, ProductMedia, ProductDimension, SiteSetting). *Done: `catalog` app (+ `ingestion.MerchantSource`, which variants/offers reference). Console: Catalog → Products (filters, detail with variants/offers/images, edit, staff moves approve/archive/restore via the docs/06 machine), Brands, Categories (materialised paths follow renames/moves); System settings → Site settings (Super Admin + re-auth). `homepage_config` gets its editor with the home page (Phase 4). Enum labels are translation keys `catalog.<enum>.<VALUE>`.* |
| P3-T02 | Ingestion models + control screens (MerchantSource, SourcePolicy, ImportRun, SourceProductRecord, DeadLetterRecord, CategoryMapping). *Done: source state machine (docs/06; activation only by policy approval), `can_run` (ADR-011), politeness limits validated (price ≥ 15 min, ≤ 2 parallel, ≥ 2 s delay, https). Console Import → Sources (form, detail: policy facts by Product Admin, approval by Super Admin + re-auth with optional expiry, any policy change withdraws approval; category mapping; recent runs), Import runs (+ detail), Dead-letter queue (resolve/ignore). Partner Manager views sources and runs. Adapter API keys will be entered in the console (ADR-031) when an adapter needs one; `credentials_ref` is not used.* |
| P3-T03 | `RawProductItem`/`NormalizedProduct` schemas; normalizers: category map, color family, size, currency, dimensions (mm parsing from text like "52□18-145"). *Done: `ingestion/schemas.py` RawProductItem; `catalog/schemas.py` NormalizedProduct (the catalog's input contract — catalog never imports ingestion); `ingestion/normalizers.py` normalize() raising NormalizationError(reason_code) for the dead-letter queue: category via the source's CategoryMapping, colour family (multilingual vocabulary, last colour word wins, joined colours = MULTI), size, gender, price/currency (price-parser; currency must be a site currency), dimensions in mm (eyewear 52□18-145 pattern, named measures in mm/cm/in), plain-text title/description, URLs within allowed domains.* |
| P3-T04 | Scrapy project `backend/scrapers` with mandatory settings (ADR-011), JSONL pipeline, extruct JSON-LD extractor base spider, Playwright opt-in by URL pattern. *Done: `scrapers/settings.py` `crawl_settings(SourceConfig)` — robots.txt obeyed, AutoThrottle, delay ≥ 2 s and ≤ 2 parallel requests whatever the source says, honest user agent `TryAnythingBot/1.0 (+<PUBLIC_SITE_URL>/pages/bot/)` (staff publish the `bot` page in Content → Pages), HTTP cache dev-only; `ValidateRawItemPipeline` + JSONL feed; `StatusStatsMiddleware` (http_stats buckets); `spiders/base.py` `JsonLdProductSpider` (Product, ProductGroup variants, @graph, AggregateOffer, absolute URLs); Playwright only for URLs matching `js_rendered_patterns`; `python -m scrapers.run --config --out` subprocess entry writing `<out>.stats.json`. Import contract: scrapers never import models/services. The ingestion worker image installs Chromium with P3-T06.* |
| P3-T05 | Feed adapter interface (`ingestion/adapters/base.py`) + one CSV/XML affiliate feed adapter. *Done: `FeedAdapter.fetch(source) → FeedResult(items, invalid, cursor, http_status, not_modified)`; polite download (bot user agent, conditional GET by ETag/Last-Modified → `last_cursor`, .gz feeds, 300 MB cap, 429/5xx retryable, 401/403/404 AdapterError). `google_feed`: Google Merchant format as RSS/Atom XML (defusedxml) or CSV/TSV; sale price → price + compare-at; age_group kids. Feed keys: `MerchantSource.credentials_encrypted` replaces `credentials_ref` (ADR-031) — entered on the source form, write-only, `{secret}` in the address. Feed sources must name an adapter; website sources a spider.* |
| P3-T06 | `ingestion.sync_source` task: lock, policy check, run spider/adapter, store records (hash dedupe), upsert transactionally, dead-letter, counts, http_stats. *Done: `ingestion.services.run_source` (+ task `ingestion.sync_source`, queue `ingestion`; console "Run import now"). Not allowed / locked → no run, no request. Records hashed without `fetched_at`; unchanged items only refresh their offer's `checked_at`. Variants of one source product share a product (via earlier records). `catalog.services.upsert_from_normalized` writes product/variant/offer/media/dimensions in one transaction; product text changes only when the source changed it, so staff edits survive; source dimensions never overwrite MANUAL/PARTNER ones; media rights from the policy (`sha256` of the URL until P3-T09 downloads files). Websites crawl in a subprocess (`ingestion/crawl.py`). Worker image `--target ingestion` adds Chromium. Quality score and auto-publish: P3-T08.* |
| P3-T07 | Beat schedules generated from `MerchantSource.schedule` (min 15 min validation). *Done: `ingestion.services.sync_schedules` keeps one PeriodicTask per source and kind (PRICE_DELTA = price_minutes, NEW_ARRIVALS = new_arrivals_hours, FULL = full_hours; queue `ingestion`), enabled exactly while `can_run`; re-synced on every source save, status move, policy save and approval. Website price checks re-read only already-imported product pages, without following links. MEDIA_HEALTH (media_days) re-checks images (P3-T09). Console shows the automatic runs on the source page.* |
| P3-T08 | Auto-pause (403/429 ratio ≥ 20% or 3 failed runs) + alert; stale-offer task; product state transitions + quality score. *Done: `catalog/quality.py` score (docs/04 §3.1; image ≥ 800 px on its short side, sizes known after P3-T09) + reasons; `catalog.services.evaluate_product` after every upsert: IMPORTED → VALIDATED/REVIEW, VALIDATED → PUBLISHED (score ≥ SiteSetting.publish_min_quality, policy ok, brand ACTIVE) or REVIEW, STALE → PUBLISHED on a fresh offer. Task `catalog.mark_stale_offers` every 30 min (seeded on migrate): offers past `stale_after_hours` stale, PUBLISHED products without a fresh offer STALE, STALE for 14 days ARCHIVED. Auto-pause after a run with ≥ 20% 403/429 or 3 failed runs in a row → PAUSED, schedules off, `CatalogAlert` SOURCE_PAUSED (model added now; its console and other rules are P3-T18).* |
| P3-T09 | Image classifier v1 (rules, CPU): person detected by MediaPipe Python PoseLandmarker (`num_poses=2`) → ON_MODEL (or MULTI_ITEM if >1 product region); else border-pixel uniformity ≥ 0.9 → CLEAN_PRODUCT; min side < 800 px → DETAIL/UNKNOWN. Store result in `image_class`; admin can override. *Done: `ingestion/media.py` — every import run fetches the source's new showable images (MEDIA_HEALTH runs, scheduled every `media_days`, re-check all): source politeness delay, bot user agent, public addresses only (no private/loopback/metadata IPs, ≤ 3 redirects re-checked), 20 MB cap, Pillow decode of JPEG/PNG/WebP/GIF only with a 40 MP limit, re-encoded to JPEG without EXIF. Size + file `sha256` saved (a repeat of another image of the product is dropped); images gone at the source (4xx) are removed and the next one becomes primary; 429/5xx count towards auto-pause. Classifier v1: PoseLandmarker lite (pinned, hash-checked; worker image ships it) 1 person → ON_MODEL, 2 → MULTI_ITEM; plain border ≥ 90% → CLEAN_PRODUCT or MULTI_ITEM for several separate shapes; else short side < 800 px → DETAIL, else UNKNOWN. A re-encoded copy goes to `public-assets` only when the policy says `media_store_allowed`. Console product page: image type select per image (`image_class_manual`, audited); the classifier never overwrites a staff choice. Products are re-scored after their images change.* |
| P3-T10 | Search vector maintenance + `/products` filters + `/brands`, `/brands/{slug}`, `/brands/{slug}/new-arrivals`, `/categories`, `/products/{slug}`, `/home`, `/search/suggest` |
| P3-T11 | Takedown workflow (F10) |
| P3-T12 | Control: brands, categories, products (edit, publish/archive via state machine), sources + policy approval (Super Admin + re-auth), import runs, dead-letter queue, source health (yield, errors, 403/429, last run), dead-letter queue |
| P3-T13 | 2 sample spiders against saved fixtures + 1 real allowed source (when OQ-7 resolved) |
| P3-T14 | Catalog translations: BrandTranslation, CategoryTranslation, ProductTranslation; translation tab per item in the control console; `translate_content` triggered on import when source text changes; search vector includes published translations |
| P3-T16 | ImportSnapshot after each SUCCEEDED run + `rollback_to_snapshot` + control action (ADR-028) |
| P3-T17 | DuplicateCandidate detection (import + nightly) + control merge/dismiss + `merged_into` redirects (ADR-028) |
| P3-T18 | CatalogAlert rules (price spike, catalog drop, paused, stale) + per-source thresholds + acknowledge in control (ADR-028) |
| P3-T15 | Shipping: `MerchantSource.content_language/ship_scope/ship_countries`, `Offer.ship_countries`; `catalog.selectors.available_in`; every catalog endpoint filtered by viewer country; brand counts per country |

## Acceptance criteria (Given / When / Then → automated test per line unless marked MANUAL)
- Given the same fixture crawled twice, then counts.created=0 on second run and no duplicate Product/Variant/Offer/Media.
- Given a record missing price, then DeadLetterRecord MISSING_PRICE and run status PARTIAL (others imported).
- Given source without approved policy, when sync triggered, then task exits without HTTP requests.
- Given schedule price_minutes=5, then validation error.
- Given fixture with 25% 429 responses, then source PAUSED and alert emitted.
- Given offer checked_at older than stale_after_hours, then offer is_stale and product not listed.
- Given quality below threshold, then product REVIEW with reasons.
- Given "52□18-145" text, then LENS_WIDTH_MM=52, BRIDGE_MM=18, TEMPLE_MM=145.
- Given TAKEN_DOWN source, then all its products ARCHIVED within the task run.
- Given `/brands/{slug}/new-arrivals`, then only PUBLISHED products with first_seen_at within window, newest first.
- `/products` list executes ≤ 6 queries (assert_max_num_queries).
- Given a product whose only offer ships to [US] and viewer country DE, then it is absent from `/products`, search and suggest, and `/products/{slug}` returns 404; brand is still listed.
- Given viewer country unknown, then no country filtering is applied.
- Given a bad run after a good one, when rollback to the last snapshot, then product statuses and offers equal the snapshot and an AuditEvent exists.
- Given two products with the same GTIN, then one OPEN DuplicateCandidate; after merge, favorites point to the primary and the old slug 301s.
- Given an offer price change above the source threshold, then a PRICE_SPIKE alert and the offer is held until acknowledged.
- Given an offer with `ship_countries=[DE]` on a LISTED source for [US], then the offer override wins.
- Given `?lang=fr` and a PUBLISHED French ProductTranslation, then title is French; with only a DRAFT, the default-language/source title is returned.
- Given a French query matching only a published French title, then search returns the product.

## Exit gate
30–50 pilot products (fixtures or real allowed source) import idempotently; totals reconcile; last-good rollback demonstrated.
