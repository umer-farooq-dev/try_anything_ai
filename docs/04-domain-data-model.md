# 04 — Domain & Data Model

Binding. Implement exactly these models, fields and constraints. Enum values are `models.TextChoices` with the
exact uppercase values shown. Field types refer to Django fields.

## 0. Common conventions

- All models inherit `core.models.BaseModel`:
  `id BigAutoField (PK, internal)`, `created_at DateTimeField(auto_now_add, db_index)`, `updated_at DateTimeField(auto_now)`.
- Exposed models also inherit `core.models.PublicIdMixin`: `public_id CharField(40, unique)` auto-filled
  `<prefix>_<ULID>` (ADR-009). Prefix is set by class attribute `PUBLIC_ID_PREFIX`.
- Money: `amount DecimalField(max_digits=12, decimal_places=2)` + `currency CharField(3)` (ISO 4217, uppercase).
  The code must exist in `localization.Currency` (validated in services); amounts are rounded to that
  currency's `minor_units` for display only (ADR-025).
- Timestamps stored UTC. Soft delete is **not** used except where a `deleted_at` field is listed.
- "Immutable" = service layer forbids update after creation; model `save()` raises `ImmutableRecordError` if
  `pk` exists and a protected field changed (this is the only allowed `save()` override).
- `subject` pattern: `subject_type CharField(choices=USER|GUEST)` + `subject_id BigIntegerField` + index
  `(subject_type, subject_id)`. Services resolve subject via `core.subjects.Subject`.
- JSON fields have a documented schema; validate with pydantic models in `<app>/schemas.py`.
- **Translation rows** (`<Owner>Translation`, ADR-026) all share: `<owner> FK CASCADE, language FK
  localization.Language PROTECT, origin enum MANUAL, MACHINE, status enum DRAFT, PUBLISHED, source_hash
  CharField(64), is_outdated bool, version PositiveInteger, published_by FK User null, published_at null`, plus
  the translated fields listed with the owner. Unique `(<owner>, language)`. Text is plain (escaped on output)
  unless the field says markdown. Served only when PUBLISHED; fallback → default language → source text.
  Implemented once as the abstract `localization.models.TranslationRow`; concrete rows add the owner FK + fields.
- **Country codes** in fields are ISO 3166-1 alpha-2 uppercase and must exist in `localization.Country`.

## ER overview

```mermaid
erDiagram
  Brand ||--o{ Product : has
  Brand ||--o{ MerchantSource : has
  Category ||--o{ Product : classifies
  Brand ||--o{ BrandCategory : shows
  Product ||--o{ Variant : has
  Variant ||--o{ Offer : priced_by
  Product ||--o{ ProductMedia : has
  Product ||--o{ ProductDimension : measured_by
  MerchantSource ||--|| SourcePolicy : governed_by
  MerchantSource ||--o{ ImportRun : runs
  ImportRun ||--o{ SourceProductRecord : captured
  Product ||--o| TryOnAsset : has
  TryOnAsset ||--o{ AssetVersion : versions
  AssetVersion ||--o{ MaterialVariant : colors
  Plan ||--o{ PlanVersion : versions
  PlanVersion ||--o{ PlanEntitlement : grants
  Plan ||--o{ PlanPrice : priced
  User ||--o{ Subscription : holds
  Subscription }o--|| PlanVersion : on
  User ||--o{ TryOnJob : owns
  VtonUpload ||--o{ TryOnJob : input
  TryOnJob ||--o| TryOnResult : produces
  Offer ||--o{ AffiliateClick : clicked
  Brand ||--o| BrandPartner : partner
```

---

## 1. `core`

### AuditEvent (immutable)
| Field | Type | Notes |
|---|---|---|
| actor_type | enum USER, STAFF, SYSTEM, PROVIDER | |
| actor_id | BigInteger null | user id for USER/STAFF |
| action | CharField(80) | dotted, e.g. `plan.published`, `asset.approved`, `source.paused` |
| target_type | CharField(60) | model label e.g. `catalog.product` |
| target_public_id | CharField(40) | |
| before | JSON null | redacted |
| after | JSON null | redacted |
| ip_prefix | CharField(45) null | IPv4 /24 or IPv6 /48 |
| trace_id | CharField(64) | |
Index: `(target_type, target_public_id, created_at)`, `(action, created_at)`.

### IdempotencyRecord
| Field | Type | Notes |
|---|---|---|
| scope | CharField(60) | e.g. `tryon.job.create` |
| subject_type / subject_id | subject | |
| key | CharField(100) | from `Idempotency-Key` header |
| request_hash | CharField(64) | sha256 of canonical body |
| response_status | SmallInteger | |
| response_body | JSON | |
| expires_at | DateTime | created_at + 24h |
Unique: `(scope, subject_type, subject_id, key)`. Same key + different hash → 409 `IDEMPOTENCY_KEY_REUSED`.

Feature flags: `django-waffle` (flags, switches). Flag names in `13-coding-standards.md` §8.

---

## 2. `accounts`

### User (custom `AUTH_USER_MODEL`, prefix `usr`)
| Field | Type | Notes |
|---|---|---|
| email | EmailField, unique on `Lower(email)` | login id; case-insensitive like CITEXT (Django 5.1 removed `CITextField`) |
| status | enum ACTIVE, SUSPENDED, DELETION_PENDING, DELETED | default ACTIVE |
| email_verified_at | DateTime null | mirrors allauth EmailAddress.verified |
| display_name | CharField(80) blank | |
| locale | CharField(35) blank | enabled `Language.code`; blank = site default (`en`) |
| timezone | CharField(50) default `UTC` | IANA name |
| display_currency | CharField(3) blank | enabled `Currency.code`; blank = site default (`USD`) |
| is_staff / is_superuser / is_active | bool | Django standard |
| country | CharField(2) blank | viewer country preference (ADR-027) |
| deleted_at | DateTime null | anonymised on deletion |
Social identities use allauth `SocialAccount` (provider, uid = Google `sub`). Do not duplicate.

### LoginProviderConfig (ADR-031)
| Field | Type | Notes |
|---|---|---|
| provider | enum `google` unique | allauth provider id |
| enabled | bool default false | on = button shown on sign-in/sign-up |
| client_id | CharField(255) blank | |
| secret_encrypted | TextField blank | `core.crypto` Fernet token; never displayed |
| updated_by | FK User null | |
Enabling requires client_id + secret. Changes audited (`login_provider.updated`) without the secret.

### UserSessionMeta
| Field | Type | Notes |
|---|---|---|
| user | FK User | |
| session_key_hash | CharField(64) unique | sha256 of Django session key |
| device_label | CharField(80) | parsed UA, e.g. "Chrome on Android" |
| ip_prefix | CharField(45) | |
| last_seen_at | DateTime | updated at most every 5 min |
| revoked_at | DateTime null | |

### GuestSession (prefix `gst`)
| Field | Type | Notes |
|---|---|---|
| token_hash | CharField(64) unique | sha256 of signed cookie value |
| device_class | enum MOBILE, TABLET, DESKTOP, UNKNOWN | |
| ip_prefix | CharField(45) | |
| ua_family | CharField(60) | |
| risk_score | SmallInteger default 0 | 0–100 |
| expires_at | DateTime | +30 days, sliding on use (max 90 days total) |
| merged_into | FK User null | |
| merged_at | DateTime null | |
Index: `(ip_prefix, created_at)`.

### ConsentRecord (immutable, append-only)
| Field | Type | Notes |
|---|---|---|
| subject_type / subject_id | subject | |
| purpose | enum TERMS, PRIVACY, CAMERA_LIVE, PHOTO_UPLOAD, PHOTO_REUSE, PERSONALIZATION, ANALYTICS, MARKETING | |
| policy_version | CharField(20) | e.g. `2026-10-01` |
| granted | bool | false = revocation |
| source | enum WEB, ADMIN, API | |
Current state = latest record per (subject, purpose). Selector: `consents.current(subject, purpose)`.

### CaptchaConfig (singleton, P2-T08, OQ-5)
`site_key CharField(255) blank, secret_encrypted Text blank (ADR-031, never displayed), risk_threshold
PositiveSmallInteger default 70 (0–100), updated_by FK User null`. On/off = waffle switch `guest_captcha`, set from
the same console screen (System settings → Bot protection, audited). A new guest whose `risk_score` (IP-prefix
guest count in the last hour + UA family; no fingerprinting) is ≥ threshold must pass Cloudflare Turnstile.

### ConsentPolicy (P2-T07)
`purpose enum (as above) unique, version CharField(20), updated_by FK User null`. The version each purpose is
granted against, set in the control console (System settings → Consent policies, audited). A grant must name
the version in force; a newer version makes older grants `up_to_date=false`. LEGAL purposes follow the LEGAL
ContentPage `policy_version` once `content` exists (P2-T15).

### DataRequest (prefix `req`)
| Field | Type | Notes |
|---|---|---|
| user | FK User | |
| type | enum EXPORT, DELETION | |
| status | enum REQUESTED, VERIFIED, PROCESSING, COMPLETED, REJECTED | |
| verified_at / completed_at | DateTime null | |
| export_object_key | CharField null | bucket `exports` |
| evidence | JSON | steps executed, counts deleted |

---

## 3. `catalog`

### Brand (prefix `brd`)
| Field | Type | Notes |
|---|---|---|
| name | CharField(120) | |
| slug | SlugField(140) unique | |
| logo | FK ProductMedia null | only if rights allow; else text logo |
| country | CharField(2) blank | ISO 3166 |
| tier | enum LUXURY, PREMIUM, HIGH_STREET, LOCAL | |
| status | enum DRAFT, ACTIVE, HIDDEN, TAKEN_DOWN | public only ACTIVE |
| is_featured | bool | |
| featured_rank | SmallInteger null | home ordering |
| description | TextField blank | |

**BrandTranslation**: `name CharField(120), description Text`.

### Category (prefix `cat`)
| Field | Type | Notes |
|---|---|---|
| parent | FK self null | |
| name | CharField(80) | |
| slug | SlugField(80) | unique within parent |
| path | CharField(255) unique | materialised, e.g. `clothing/dresses` |
| kind | enum GLASSES, SUNGLASSES, WATCH, BRACELET, RING, EARRINGS, NECKLACE, BAG, SHOES, CLOTHING, OTHER | drives try-on plugin |
| garment_type | enum NONE, TOP, BOTTOM, FULL_BODY | for VTON masks |
| default_tryon_mode | enum (see TryOnMode) | |
| sort_order | SmallInteger | |
| is_active | bool | |

**CategoryTranslation**: `name CharField(80)`.

**TryOnMode enum (ADR D-09):** `NONE, LIVE_2D, LIVE_3D, PHOTO_GENERATIVE, SIZE_ONLY, VIEWER_360`.
Beta is a separate boolean, never an enum value.

### BrandCategory
`brand FK, category FK, is_visible bool, sort_order, product_count Integer (cached, updated by service)`.
Unique `(brand, category)`.

### Product (prefix `prd`)
| Field | Type | Notes |
|---|---|---|
| brand | FK Brand PROTECT | |
| category | FK Category PROTECT | |
| title | CharField(255) | |
| slug | SlugField(300) unique | `{brand-slug}-{title-slug}-{last6 of ULID}` |
| description | TextField blank | sanitized plain text |
| gender | enum WOMEN, MEN, UNISEX, KIDS | |
| season | CharField(20) blank | |
| status | enum IMPORTED, VALIDATED, REVIEW, PUBLISHED, STALE, ARCHIVED | see `06` |
| quality_score | SmallInteger 0–100 | see §3.1 |
| unpublished_reasons | ArrayField(CharField) | codes: NO_PERMISSION, NO_PRICE, NO_MEDIA, NO_TAXONOMY, BAD_AFFILIATE_URL, LOW_QUALITY, TAKEN_DOWN |
| tryon_mode | enum TryOnMode | denormalized; recomputed on asset publish |
| tryon_beta | bool default false | |
| primary_media | FK ProductMedia null | |
| first_seen_at | DateTime | new arrivals |
| published_at | DateTime null | |
| attributes | JSON | `{material, pattern, occasion[], formality}` |
| search_vector | SearchVectorField | GIN |
| merged_into | FK self null | set when merged as a duplicate (ADR-028) |
Indexes: `(brand, category, status)`, `(status, first_seen_at)`, GIN(search_vector), trigram GIN on title.
`search_vector` covers the source text and every PUBLISHED translation (`simple` config, ADR-026).

**ProductTranslation**: `title CharField(255), description Text`.

**New arrival rule:** `status=PUBLISHED and first_seen_at >= now() - SiteSetting.new_arrival_days` (default 30).

#### 3.1 Quality score (computed by `catalog.services.quality.score(product)`)
identity 25 (brand+title+source ids), price/availability 20, media 20 (≥1 image ≥ 800px), taxonomy 15,
size/color attributes 10, affiliate/product URL valid 10. Publish threshold `SiteSetting.publish_min_quality` (default 70).

### Variant (prefix `var`)
| Field | Type | Notes |
|---|---|---|
| product | FK Product CASCADE | |
| source | FK ingestion.MerchantSource PROTECT | |
| source_variant_id | CharField(120) | |
| sku | CharField(80) blank | |
| gtin | CharField(14) blank | db_index |
| color_name | CharField(60) blank | as source |
| color_family | enum BLACK, WHITE, GREY, BROWN, BEIGE, RED, PINK, ORANGE, YELLOW, GREEN, BLUE, PURPLE, GOLD, SILVER, MULTI, OTHER | normalized |
| color_hex | CharField(7) blank | swatch |
| size_label | CharField(20) blank | |
| is_active | bool | |
Unique `(source, source_variant_id)`.

### Offer (prefix `ofr`)
| Field | Type | Notes |
|---|---|---|
| variant | FK Variant CASCADE | |
| source | FK MerchantSource | |
| amount / currency | money | |
| compare_at_amount | Decimal null | old price |
| in_stock | bool | |
| product_url | URLField(1000) | canonical merchant page |
| affiliate_url | URLField(2000) blank | if affiliate program |
| checked_at | DateTime | last confirmation |
| is_stale | bool | set by stale task |
| held | bool | PRICE_SPIKE (ADR-028): kept stale until staff acknowledge the alert; cleared by rollback |
| ship_countries | ArrayField(CharField(2)) null | overrides the source rule when the feed supplies shipping (ADR-027) |
Unique `(variant, source)`. Index `(in_stock, is_stale)`. Stale when `now - checked_at > source.stale_after_hours` (default 48).

### ProductMedia (prefix `med`)
| Field | Type | Notes |
|---|---|---|
| product | FK Product CASCADE | |
| variant | FK Variant null | color-specific images |
| role | enum PRIMARY, GALLERY, SWATCH, LOGO | |
| image_class | enum CLEAN_PRODUCT, ON_MODEL, MULTI_ITEM, DETAIL, UNKNOWN | from classifier |
| image_class_manual | bool | set by staff in the console; the classifier then leaves `image_class` alone |
| source_url | URLField(2000) | |
| object_key | CharField(300) blank | copy in storage (only if rights allow storing) |
| sha256 | CharField(64) db_index | dedupe: of the file once downloaded (of the URL before) |
| width / height | Integer | |
| rights_status | enum UNKNOWN, PENDING, APPROVED, RESTRICTED, REVOKED | inherits from source policy |
| sort_order | SmallInteger | |
Unique `(product, sha256)`.

### DuplicateCandidate (ADR-028)
`primary_product FK Product, duplicate_product FK Product, reason enum SAME_GTIN, SAME_SKU, SIMILAR_TITLE_IMAGE,
score SmallInteger 0–100, status enum OPEN, MERGED, DISMISSED, reviewed_by FK User null, reviewed_at null`.
Unique `(primary_product, duplicate_product)`; check primary ≠ duplicate.

### ProductDimension
`product FK, key enum (LENS_WIDTH_MM, LENS_HEIGHT_MM, BRIDGE_MM, TEMPLE_MM, FRAME_WIDTH_MM, CASE_DIAMETER_MM,
CASE_THICKNESS_MM, LUG_WIDTH_MM, STRAP_WIDTH_MM, EARRING_DROP_MM), value_mm Decimal(7,2),
source enum SOURCE, MANUAL, PARTNER`. Unique `(product, key)`.

### SiteSetting (singleton)
`new_arrival_days=30, publish_min_quality=70, past_due_grace_days=3,
refund_approval_threshold (money, default 100.00 USD), homepage_config JSON`. Edited only by Super Admin (audited).
`homepage_config` = `{show_categories, show_featured_brands, show_new_arrivals: bool, new_arrivals_count 1–48,
hero_product: slug|"", banners: [{title ≤ 80, text ≤ 160, link: /path or https, image_url: https}] ≤ 3,
hero_video_key, step_video_keys[3]: public-assets keys|"", show_how_it_works, show_brand_rails: bool,
brand_cards_count 1–24, brand_rails_count 1–12, brand_rail_products 2–12}` (ADR-041); defaults in
`catalog.selectors.HOMEPAGE_DEFAULTS`. Edited in Catalog → Home page (`catalog.change_homepage`, audited).
Stored as `refund_approval_threshold_amount` + `refund_approval_threshold_currency` (money convention, §0).
`renewal_reminder_days` (default 3, 0 = off): renewal reminder emails (P5-T11).

---

## 4. `ingestion`

### MerchantSource (prefix `src`)
| Field | Type | Notes |
|---|---|---|
| brand | FK Brand | |
| name | CharField(120) | |
| type | enum PARTNER_API, BRAND_API, AFFILIATE_FEED, ALLOWED_SCRAPE, MANUAL | |
| status | enum PROPOSED, POLICY_REVIEW, ACTIVE, PAUSED, DISABLED, TAKEN_DOWN | see `06` |
| base_url | URLField | |
| allowed_domains | ArrayField(CharField) | also used for affiliate allowlist |
| spider_name | CharField(80) blank | registered Scrapy spider |
| js_rendered_patterns | ArrayField(CharField) | URL globs needing Playwright |
| adapter | CharField(80) blank | feed/API adapter class key |
| schedule | JSON | `{"price_minutes":30,"new_arrivals_hours":6,"full_hours":24,"media_days":7}`; price_minutes ≥ 15 |
| max_concurrency | SmallInteger default 1 | ≤ 2 |
| download_delay_s | Decimal default 2.0 | ≥ 2.0 |
| stale_after_hours | SmallInteger default 48 | |
| credentials_encrypted | Text blank | feed/API key entered in the console (core.crypto, write-only, audited; ADR-031); `{secret}` in `base_url` is replaced by it at fetch time |
| last_cursor | JSON null | feed cursor/etag |
| consecutive_failures | SmallInteger | |
| paused_reason | CharField blank | |
| migrated_to | FK self null | Phase 11 |
| price_change_alert_percent | Decimal(5,2) default 50 | ADR-028 |
| catalog_drop_alert_percent | Decimal(5,2) default 30 | ADR-028 |
| content_language | CharField(35) | `Language.code` of imported text (ADR-026) |
| ship_scope | enum WORLDWIDE, LISTED | default LISTED |
| ship_countries | ArrayField(CharField(2)) | used when LISTED; GIN index |

### SourcePolicy (1-1 MerchantSource)
`robots_reviewed_at, robots_allows bool, terms_url, terms_summary Text, catalog_display_allowed bool,
media_display_allowed bool, media_store_allowed bool, media_transform_allowed bool (3D/VTON derivation),
affiliate_program CharField, evidence_object_key, approved_by FK User null, approved_at null, expires_at null, notes`.
Source may run only if `approved_at` set, not expired, and `catalog_display_allowed`.

### ImportRun (prefix `run`)
| Field | Type | Notes |
|---|---|---|
| source | FK | |
| kind | enum PRICE_DELTA, NEW_ARRIVALS, FULL, MEDIA_HEALTH, MANUAL_UPLOAD, ROLLBACK | |
| status | enum QUEUED, RUNNING, SUCCEEDED, PARTIAL, FAILED, CANCELED | |
| started_at / finished_at | DateTime null | |
| counts | JSON | `{fetched, parsed, created, updated, unchanged, dead_lettered, hidden_stale}` |
| http_stats | JSON | `{"2xx":0,"3xx":0,"403":0,"404":0,"429":0,"5xx":0}` |
| error_summary | TextField blank | |
| celery_task_id | CharField blank | |

### SourceProductRecord (immutable)
`source FK, run FK, source_product_id CharField(120), source_variant_id CharField(120), url, payload JSON
(normalized RawProductItem), payload_hash CharField(64), raw_object_key blank`.
Unique `(source, source_variant_id, payload_hash)` → identical re-fetch creates nothing.

### DeadLetterRecord (prefix `dlr`)
`source, run, record FK null, reason_code enum (SCHEMA_INVALID, MISSING_PRICE, UNKNOWN_CATEGORY, UNKNOWN_CURRENCY,
BAD_URL, MEDIA_FAILED, OTHER), detail Text, status enum OPEN, RESOLVED, IGNORED, resolved_by, resolved_at`.

### ImportSnapshot (immutable, ADR-028)
`source FK, run 1-1 ImportRun (SUCCEEDED), state JSON {products: {<public_id>: status}, offers: {<public_id>:
{amount, currency, in_stock, is_stale}}}`. Latest 10 per source kept (purge task).

### CatalogAlert (ADR-028)
`source FK, run FK null, kind enum PRICE_SPIKE, CATALOG_DROP, SOURCE_PAUSED, SOURCE_STALE, details JSON,
offer FK catalog.Offer null, acknowledged_by FK User null, acknowledged_at null`.
Index `(source, acknowledged_at)`.

### CategoryMapping
`source FK, source_category CharField(255), category FK`. Unique `(source, source_category)`.

**RawProductItem schema** (pydantic, `ingestion/schemas.py`): `source_product_id, source_variant_id, url, title,
brand_name, description, category_path_raw, gender_raw, color_raw, size_raw, gtin, sku, price (str), currency,
compare_at_price, in_stock, image_urls[], dimensions_raw{}, affiliate_url, fetched_at`.

---

## 5. `assets`

### TryOnAsset (prefix `ast`)
`product FK (unique), kind (Category.kind), mode enum TryOnMode, status enum MISSING, GENERATING, IN_REVIEW, LIVE,
FAILED, active_version FK AssetVersion null`.

### AssetVersion (prefix `asv`)
| Field | Type | Notes |
|---|---|---|
| asset | FK | |
| version | PositiveInteger | unique with asset |
| origin | enum AI_GENERATED, ARTIST, PARTNER_CAD, MANUAL_UPLOAD | |
| state | enum DRAFT, AUTO_VALIDATED, HUMAN_APPROVED, PUBLISHED, REJECTED, RETIRED | see `06` |
| source_glb_key | CharField | raw draft (ingestion-raw) |
| glb_high_key / glb_low_key | CharField | optimized, public-assets after publish |
| bytes_high / bytes_low | Integer | |
| triangles_high / triangles_low | Integer | |
| dimensions_mm | JSON | measured `{width, height, depth}` |
| calibration | JSON | schema §5.1 |
| validation_report | JSON | `{checks:[{name, passed, value, limit}], passed:bool}` |
| generator | JSON | `{model, version, checksum, seed, licence}` |
| thumbnails | JSON | `{front, side, top}` keys |
| gpu_seconds | Decimal null | |
| reject_reason | CharField blank | |
Immutable after PUBLISHED (except state → RETIRED).

#### 5.1 Calibration schema
```json
{ "anchor": "NOSE_BRIDGE|WRIST_CENTER|EARLOBE_LEFT|EARLOBE_RIGHT",
  "real_width_mm": 142.0, "scale_factor": 1.0,
  "offset_m": [0.0, -0.004, 0.012], "rotation_deg": [0, 0, 0],
  "occluder": "HEAD_V1|HAND_V1|NONE",
  "lod": {"mobile": "low", "desktop": "high"} }
```

### MaterialVariant
`asset_version FK, variant FK catalog.Variant, overrides JSON {"<material_name>": {"base_color":"#RRGGBB",
"texture_key":null,"metalness":0.2,"roughness":0.5}}`. Unique `(asset_version, variant)`.

### AssetGenerationJob (prefix `agj`)
`product FK, input_media FK ProductMedia, status enum QUEUED, BG_REMOVAL, GENERATING, SCALING, VALIDATING, DONE,
FAILED, error_code enum (NO_CLEAN_IMAGE, NO_DIMENSIONS, BG_REMOVAL_FAILED, GENERATION_FAILED, TIMEOUT,
VALIDATION_FAILED, LICENCE_BLOCKED), attempts, idempotency_key unique, gpu_seconds, cost_estimate money,
result_version FK AssetVersion null, requested_by FK User`.

### QAReview (immutable)
`asset_version FK, reviewer FK User, decision enum APPROVE, REJECT, SEND_TO_ARTIST, checklist JSON
{scale_ok, shape_ok, logo_ok, color_ok, anchors_ok, device_render_ok}, notes`.

### ModelRegistryEntry
`name, version, checksum, source_url, code_licence, weights_licence, territory_notes, commercial_allowed bool,
reviewed_by, reviewed_at, retire_at null`. Unique `(name, version)`. GPU tasks refuse unregistered or
`commercial_allowed=false` models.

---

### Console-edited asset configuration (Phase 6)
- **AssetSettings** (singleton): `triangles_low/high, bytes_low/high, texture_low/high, dimension_tolerance_pct,
  floating_part_pct, max_jobs_per_product_per_day, auto_select_enabled, auto_select_batch`.
- **KindProfile**: `kind (Category.kind) unique, enabled, tryon_mode (LIVE_3D|VIEWER_360), scale_dimension
  (DimensionKey|blank), scale_axis X|Y|Z, default_size_mm null, anchor (NOSE_BRIDGE, WRIST_CENTER, EARLOBE_LEFT/RIGHT,
  NECK_BASE, FINGER, NONE), occluder, use_temple_template`.
- **GpuServiceConfig** (singleton): `enabled, base_url, secret_encrypted (write-only), timeout_bg/3d/vton_seconds,
  cost_per_gpu_second + cost_currency, last_check_at/ok/detail`.
- ModelRegistryEntry adds `purpose (BG_REMOVAL|IMAGE_TO_3D|VTON)` and `is_active` (one active per purpose);
  AssetVersion adds `public_high_key/public_low_key, published_at`; QAReview adds `seconds_spent`;
  AssetGenerationJob adds `error_detail, cost_currency, started_at, finished_at`.

---

## 6. `subscriptions`

### FeatureDefinition
`key CharField(60) unique`, `data_type enum BOOLEAN, COUNT, ALLOWLIST, DURATION_DAYS`, `unit`, `description`.
Seeded keys (stable in code):
`TRYON_LIVE (COUNT), TRYON_PHOTO (COUNT, GPU credits), VIEWER_360 (BOOLEAN), HISTORY_DAYS (DURATION_DAYS),
SAVED_LOOKS_MAX (COUNT), FAVORITES_MAX (COUNT), PRIORITY_QUEUE (BOOLEAN), RESULT_DOWNLOAD (BOOLEAN)`.

### Plan (prefix `pln`)
`code SlugField unique, name, audience enum GUEST, FREE, PAID, is_public bool, rank SmallInteger, trial_days,
tagline CharField(160), bullets Text (one per line), status enum ACTIVE, ARCHIVED, current_version FK PlanVersion null`.
(`marketing {tagline, bullets[]}` in the API is built from tagline + bullets, which the translation registry can
translate field by field.)
Exactly one ACTIVE plan with audience GUEST and one with FREE (DB constraint via partial unique index).
**PlanTranslation**: `name CharField(80), tagline, bullets` (always staff-reviewed, never auto-published).

### PlanVersion (prefix `plv`)
`plan FK, version PositiveInteger, status enum DRAFT, PUBLISHED, SUPERSEDED, effective_from DateTime,
published_by FK User null, published_at`. Unique `(plan, version)`. Immutable once PUBLISHED.

### PlanEntitlement
`plan_version FK, feature FK, value JSON, reset_period enum NONE, ROLLING_24H, DAILY, MONTHLY, BILLING_CYCLE`.
Value schemas: BOOLEAN `{"enabled":true}`; COUNT `{"limit":30}` or `{"unlimited":true}`; DURATION_DAYS `{"days":90}`;
ALLOWLIST `{"values":[...]}`. Unique `(plan_version, feature)`.

### PlanBrandAccess / PlanCategoryAccess
`plan_version FK, brand|category FK, allowed bool, mode_override enum TryOnMode null`. If a plan version has
**no** rows of a type, access is "all published". Unique per pair.

### PlanPrice (prefix `prc`, immutable)
`plan FK, currency, amount, interval enum MONTH, YEAR, interval_count SmallInteger default 1, provider CharField,
provider_price_ref CharField, status enum ACTIVE, RETIRED`.

### Subscription (prefix `sub`)
`user FK, plan_version FK, price FK PlanPrice null, provider, provider_subscription_ref (unique with provider),
status enum TRIALING, ACTIVE, PAST_DUE, SUSPENDED, CANCEL_AT_PERIOD_END, CANCELED, INCOMPLETE,
current_period_start, current_period_end, trial_end null, cancel_at_period_end bool, canceled_at null,
provider_updated_at DateTime (ordering guard), renewal_reminded_for DateTime null (one reminder per period)`.
Effective plan: newest subscription with status in ACCESSIBLE = {TRIALING, ACTIVE, PAST_DUE (grace),
CANCEL_AT_PERIOD_END}; otherwise FREE plan current version. (Users never have status FREE stored; FREE/GUEST are
computed.) Grace days for PAST_DUE: `SiteSetting.past_due_grace_days` (default 3).

### UsageCounter
`subject_type/subject_id, feature FK, window_start, window_end, consumed Integer, reserved Integer,
limit_snapshot JSON`. Unique `(subject_type, subject_id, feature, window_start)`.
Check: `consumed + reserved <= limit` enforced in service under row lock.

### UsageLedger (prefix `ulg`, immutable)
`counter FK, entry_type enum RESERVE, COMMIT, RELEASE, GRANT, ADJUST, amount SmallInteger, reservation_id
CharField(40) db_index, idempotency_key CharField(100) unique, reference_type, reference_public_id, actor FK User null`.
A reservation has exactly one RESERVE and at most one of COMMIT/RELEASE (enforced in service + partial unique index).
Expired reservations (>30 min without commit/release) auto-released by task `usage.release_stale`.

### AccessOverride
`user FK, feature FK null, brand FK null, category FK null, value JSON, reason Text, expires_at, granted_by FK User`.

---

## 7. `billing`

- **GatewayConfig**: `provider CharField unique, enabled, mode enum SANDBOX, LIVE, countries Array, currencies Array,
  display_order, title (shown to customers), image_png (logo ≤ 600×200), publishable_key, secret_encrypted,
  webhook_secret_encrypted, last_webhook_at, last_check_at/ok`. Secrets are Fernet-encrypted and write-only (ADR-031);
  Stripe keys must match the mode (sk_test_/pk_test_ in SANDBOX, sk_live_/pk_live_ in LIVE); switching the mode clears
  the saved secrets. Turning a gateway on needs secret, publishable key, webhook secret and title.
- **BillingCustomer**: `user FK, provider, provider_customer_ref`. Unique `(provider, provider_customer_ref)`.
- **PaymentEvent** (immutable after processed): `provider, event_id, event_type, payload JSON (redacted: no card
  data, no full emails), signature_verified bool, status enum RECEIVED, PROCESSED, IGNORED, FAILED, error Text,
  received_at, processed_at`. Unique `(provider, event_id)`.
- **Invoice** (prefix `inv`): `user, subscription, provider, provider_invoice_ref unique-with-provider, number,
  currency, amount_due, amount_paid, status enum DRAFT, OPEN, PAID, VOID, UNCOLLECTIBLE, REFUNDED,
  issued_at, paid_at, hosted_url`.
- **Refund**: `invoice FK, amount, reason, status enum REQUESTED, APPROVED, SUBMITTED, SUCCEEDED, FAILED,
  requested_by, approved_by null`. Above `SiteSetting.refund_approval_threshold` requires second approver.
- **CheckoutAttempt**: `user, price, provider, provider_checkout_ref, idempotency_key unique, status enum CREATED,
  COMPLETED, EXPIRED, FAILED`.

---

## 8. `tryon`

### TryOnSession (prefix `tss`) — live AR
`subject, product FK, variant FK null, mode, device_class, consent FK ConsentRecord, reservation_id,
status enum STARTED, RENDERED, COMPLETED, ABANDONED, FAILED, failure_reason enum (PERMISSION_DENIED,
NO_WEBGL, MODEL_LOAD_FAILED, TRACKING_LOST, UNSUPPORTED_DEVICE, OTHER) null, started_at, rendered_at, ended_at,
avg_fps Decimal null`.

### 2D try-on and per-kind switches (Phase 9)
- AssetVersion adds `format (GLB|SPRITE), sprite_key, public_sprite_key`; a SPRITE version is the product photo with
  its background removed, sized in `dimensions_mm` (width, height). Publishing it sets the asset/product mode LIVE_2D;
  publishing a GLB sets LIVE_3D for worn kinds, VIEWER_360 otherwise.
- KindProfile adds `live_enabled, default_offset_mm, default_rotation_deg`; `tryon_mode` may be LIVE_2D (wearables'
  default until a GPU makes 3D models).
- AssetSettings adds `auto_publish_sprites (default on), sprite_min_px`. LiveSettings adds `earring_hide_yaw_deg`.

### Live try-on configuration and QA (Phase 7)
- **LiveSettings** (singleton): `stable_frames, min_confidence, fps_floor, low_fps_seconds, smoothing_min_cutoff,
  smoothing_beta, camera_fov_deg, face_model_url, hand_model_url (blank = bundled), anchor_points (mm in the canonical
  face), head_size_mm, head_centre_mm, wrist_size_mm, finger_width_mm, abandon_minutes`.
- TryOnSession adds `kind, asset_version FK, tier, idempotency_key unique, startup_ms`.
- **DeviceCheck**: `asset_version FK, device_class, device_name, results JSON (six checks), measured_fps, passed,
  notes, checked_by`.
- **AlignmentReport**: `asset_version FK, device_class, reason (TOO_BIG, TOO_SMALL, WRONG_PLACE, SHAKY, WRONG_COLOUR,
  OTHER), subject_hash, resolved_at, resolved_by` — never an image.

### VtonUpload (prefix `upl`)
`subject, object_key (private-uploads), content_type, bytes, sha256, width, height, consent FK (PHOTO_UPLOAD),
reuse_allowed bool (PHOTO_REUSE consent), status enum PENDING_UPLOAD, UPLOADED, VALIDATED, REJECTED, DELETED,
reject_reason enum (BAD_TYPE, TOO_LARGE, TOO_SMALL, MALWARE, NO_PERSON, MULTIPLE_PEOPLE, POLICY) null,
expires_at (created + 24h), deleted_at`.

### TryOnJob (prefix `job`)
`subject, upload FK, product FK, variant FK, garment_media FK ProductMedia, garment_type, status enum QUEUED,
RUNNING, POSTPROCESSING, SUCCEEDED, FAILED, CANCELED, EXPIRED, progress SmallInteger, priority SmallInteger
(0 normal, 10 priority plan), provider CharField, model_version CharField, attempts, error_code enum
(INVALID_INPUT, UNSUPPORTED_POSE, UNSUPPORTED_GARMENT, MODEL_ERROR, TIMEOUT, POLICY, PROVIDER_DOWN) null,
idempotency_key, reservation_id, queued_at, started_at, finished_at, gpu_seconds, cost_estimate money`.
Index `(status, priority, queued_at)`.

### TryOnResult (prefix `res`)
`job 1-1, upload FK, variant FK, object_key (private-results), width, height, quality_score SmallInteger null,
safety_flags JSON, expires_at (created + 30d), deleted_at, user_action enum NONE, SAVED, DELETED`.
Partial unique `(upload, variant) where deleted_at is null` → color-switch cache.

### Photo try-on additions (Phase 8)
- VtonUpload/TryOnJob carry `subject_type/subject_id` (guest → user merge moves them); TryOnJob money is
  `cost_estimate_amount + cost_estimate_currency` (§0 money convention).
- **VtonSettings** (singleton pk=1, console → Advanced → Photo try-on settings): `max_upload_mb 10, min_side_px 512,
  max_pixels 40M, upload_ttl_hours 24, reuse_ttl_days 30, result_ttl_days 30, max_attempts 3,
  queue_wait_limit_seconds 60, expected_gpu_seconds 10, daily_gpu_spend_cap 0 (= none), gpu_price_per_second,
  cost_currency USD`, and the capture guide (docs/08 §5.2) `guide_min_height .60, guide_max_height .90,
  guide_level .05, guide_arms .08, guide_visibility .60, guide_hold_seconds 1.5, countdown_seconds 3,
  capture_max_px 1920, capture_quality .90`. The admission-control caps live here (docs/10 §5 said SiteSetting) so
  all photo try-on numbers are on one console page. On/off is the `vton_enabled` switch on the same page.
- Storage: validated photos are re-encoded JPEGs tagged `retention=short` (bucket backstop 24 h) or `long` (reuse,
  backstop 90 days); the hourly task `tryon.expire_vton` deletes on time. `private-uploads` allows browser PUT from
  `STORAGE_CORS_ORIGINS` (infra setting).

---

## 9. `affiliate`

- **AffiliateClick** (prefix `clk`): `offer FK, subject_hash CharField(64) (HMAC of subject, rotating monthly
  salt), token_id CharField(40) indexed, destination_domain, page_context enum PDP, LOOK, COMPARE, TRYON_RESULT,
  country CharField(2) blank`. Unique `(token_id, subject_hash)`: a cached PDP shares one token between viewers,
  so a click is recorded once per token and viewer.
- **Conversion**: `click FK null, network, network_ref, amount, currency, commission_amount, status enum PENDING,
  APPROVED, REJECTED, occurred_at`. Unique `(network, network_ref)`.

Redirect token = `django.core.signing.dumps({"o": offer_public_id, "t": token_id, "c": page_context}, salt="affiliate")`,
max_age 24h.

---

## 10. `engagement`

- **Favorite**: `subject_type/subject_id, product, variant null`. Unique `(subject_type, subject_id, product, variant)`.
- **SavedLook** (prefix `lok`): `subject_type/subject_id, title CharField(80)`; **SavedLookItem**: `look FK, product,
  variant null, position SmallInteger`. Max items 8.
- **StyleProfile** (1-1 user): `sizes JSON {top, bottom, shoe, ring}, budget_min, budget_max, currency, colors
  Array(color_family), occasions Array enum (CASUAL, OFFICE, WEDDING, PARTY, EID, SPORT, TRAVEL), disliked_tags
  Array, personalization_enabled bool default true`.
- Favorites/looks use subject fields so guest→user merge is a single UPDATE (duplicates resolved by keeping the user's row).

### Phase 10 additions
- SavedLook adds `is_editorial bool` (P10-T04): a staff-curated look (subject = the curator), never listed in anyone's
  `/looks`; the ranker uses it for COMPLETES_LOOK. The "max items 8" is `RecommendationSettings.look_max_items`.
- **RecommendationSettings** (singleton pk=1, console → Advanced → Recommendations): `weight_preference .25,
  weight_size .20, weight_budget .15, weight_compatibility .15, weight_freshness .10, weight_quality .10,
  weight_popularity .05, reason_min_signal .50, rail_size 8, candidate_pool 400, popularity_days 30,
  look_max_items 8, neutral_colors Array(color_family)`. The on/off is the `recommendations_enabled` switch.
- Favorites and look items follow a merged product (ADR-028) through `catalog.services.register_product_merge`.
- Disliked tags match a product's `attributes` values (material, pattern, formality, occasions) and colour families.

---

## 11. `analytics`

### Event (prefix `evt`, partition later)
`event_id UUID unique (client-generated), name enum (see list), subject_hash, session_id CharField(40),
brand FK null, product FK null, properties JSON (allowlisted keys per name), device_class, app_version,
occurred_at, received_at`.
Names: `PAGE_VIEW, BRAND_VIEW, CATEGORY_VIEW, PDP_VIEW, SEARCH, TRYON_CTA_CLICK, TRYON_PERMISSION_GRANTED,
TRYON_PERMISSION_DENIED, TRYON_RENDERED, TRYON_QUALITY, TRYON_COLOR_SWITCH, VTON_CAPTURED, VTON_RESULT_VIEWED,
FAVORITE_ADD, LOOK_SAVE, OUTBOUND_CLICK, SIGNUP_WALL_SHOWN, SIGNUP_COMPLETED, CHECKOUT_STARTED`.
Allowed property keys per name are defined in `analytics/schemas.py`; unknown keys dropped. Never images,
landmarks, emails, free text.

---

### DailyFunnel (P10-T05)
`day Date, brand FK, product FK, views, tryon_starts, tryon_renders, vton_results, saves, outbound_clicks`.
Unique `(day, product)`. Rebuilt hourly by Beat task `analytics.build_funnel` (yesterday + today, UTC days).
Sources: views = PDP_VIEW, vton_results = VTON_RESULT_VIEWED, saves = FAVORITE_ADD + LOOK_SAVE events (deduplicated
by event_id); try-on starts/renders = live TryOnSession rows; outbound clicks = AffiliateClick rows (reconciles ±0).

---

## 12. `partners`

- **BrandPartner** (prefix `ptn`): `brand 1-1, status enum PROSPECT, NEGOTIATING, ACTIVE, PAUSED, ENDED,
  contact JSON {name, email, phone}, owner FK User (Partner Manager)`.
- **PartnerAgreement**: `partner FK, rights JSON {catalog, media_display, media_store, media_transform_3d, vton,
  affiliate}, commission_terms Text, starts_at, ends_at, document_key`.
- **BrandReport** (prefix `rpt`): `partner FK, period_start, period_end, metrics JSON (schema in phase-11),
  object_key (exports), generated_by, generated_at`.
- Phase 11 additions: PartnerAgreement adds `rights_revoked_at` (the end-of-agreement flow ran once).
  **SourceMigration**: `source FK, target FK (MerchantSource), matched, new_items, unmatched JSON [{variant,
  product, title, gtin, sku, url}], created_by` (P11-T05 record for manual review).
  **PartnerSettings** (singleton pk=1): `min_cohort 20, expiry_warning_days 30, demo_link_days 14,
  takedown_sla_hours 24`. Report `conversions` is `null` until affiliate-network conversions are connected.
- End of agreement: a daily Beat task `partners.end_agreements` (and ending the partnership) revokes media rights
  when the agreement granted `media_display` and no newer agreement covers the partner: the brand's PARTNER_API
  source policies lose display/store/transform and their images are hidden and stored copies deleted.

---

## 13. `localization` (ADR-025)

Language and Currency are addressed by `code` in the API (no `public_id`). All writes go through
`localization.services` and record an `AuditEvent`.

### Language
| Field | Type | Notes |
|---|---|---|
| code | CharField(35) unique | BCP 47, regex `^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$`, e.g. `en`, `fr`, `pt-BR` |
| name | CharField(80) | English name |
| native_name | CharField(80) | shown in the language switcher |
| direction | enum LTR, RTL | default LTR |
| enabled | bool | only enabled languages are selectable |
The default language cannot be disabled or deleted (service rule + PROTECT FK from LocalizationSettings).

### Currency
| Field | Type | Notes |
|---|---|---|
| code | CharField(3) unique | ISO 4217 uppercase |
| name | CharField(80) | |
| symbol | CharField(8) | |
| minor_units | SmallInteger 0–4 | check constraint |
| symbol_position | enum BEFORE, AFTER | |
| enabled | bool | disabled = not offered as display currency; existing offers/prices keep it |
The default currency cannot be disabled or deleted.

### CurrencyRate (immutable)
| Field | Type | Notes |
|---|---|---|
| base_currency / quote_currency | FK Currency PROTECT | check base ≠ quote |
| rate | Decimal(20,8) | check > 0; 1 base = rate quote |
| source | CharField(80) default `manual` | |
| effective_at | DateTime | |
| expires_at | DateTime null | > effective_at; past = stale |
| created_by | FK User null | |
Unique `(base_currency, quote_currency, effective_at)`. Current rate = latest `effective_at <= now` not expired.
A correction is a new row. Used only for **estimated** display conversions (ADR-025).

### TranslationKey
`namespace SlugField(60), key SlugField(100), source_text Text (English), placeholders Array(CharField) (names
used as `{name}`), is_plural bool (requires `count` placeholder)`. Unique `(namespace, key)`.
Service rejects a key whose declared placeholders differ from those in `source_text`.

### Translation
`language FK, translation_key FK PROTECT, value Text, status enum DRAFT, PUBLISHED, version PositiveInteger
(incremented on every edit), published_by FK User null, published_at null`. Unique `(language, translation_key)`.
Publish rejected unless the value's placeholders equal the key's. Output always HTML-escaped.
Selector `localization.selectors.t(key, language, **params)` → published value → default-language value → English source.

### Country
| Field | Type | Notes |
|---|---|---|
| code | CharField(2) unique | ISO 3166-1 alpha-2 uppercase |
| name | CharField(80) | English name; UI name via translation key `country.<code>` |
| enabled | bool | only enabled countries are selectable/resolved |
| default_language | FK Language null | first-visit language for this country |
| default_currency | FK Currency null | first-visit display currency for this country |
Full ISO list seeded once as data (all enabled); staff edit afterwards (ADR-027).

### LocalizationSettings (singleton, id = 1)
`default_language FK Language PROTECT, default_currency FK Currency PROTECT, auto_publish_machine bool
default false` (ADR-026). Seeded `en` / `USD`.
Changed only by Super Admin with re-auth; change never rewrites stored prices, offers or invoices.

### MachineTranslationConfig (singleton, pk = 1; OQ-11, ADR-031)
`provider enum DEEPL, GOOGLE, FAKE (FAKE only where settings allow), api_key_encrypted text (core.crypto; never
displayed), last_error varchar(40) blank, last_error_at null, updated_by FK User null`. On/off is the waffle switch
`auto_translate`; saved from System settings → Machine translation (Super Admin + re-auth), which tests the key
before switching on.

---

## 14. `content` (ADR-026)

Admin-edited pages and emails; no page or email text lives in template files.

### ContentPage
| Field | Type | Notes |
|---|---|---|
| slug | SlugField(80) unique | URL `/<lang>/pages/<slug>/`; legal pages use fixed slugs `terms`, `privacy`, `refund`, `affiliate-disclosure`, `cookies`, and `bot` for `/bot/` |
| kind | enum LEGAL, INFO | LEGAL pages are versioned for consent |
| title | CharField(160) | source text in the default language |
| body | TextField | markdown, rendered with a safe renderer (no raw HTML) |
| policy_version | CharField(20) blank | LEGAL only; referenced by ConsentRecord.policy_version |
| status | enum DRAFT, PUBLISHED | |
**ContentPageTranslation**: `title CharField(160), body Text (markdown)`.

### EmailTemplate
| Field | Type | Notes |
|---|---|---|
| key | CharField(80) unique | e.g. `account.verify_email`, `billing.receipt`; the code sends by key only |
| subject | CharField(200) | source text |
| body | TextField | markdown; placeholders `{name}` |
| placeholders | ArrayField(CharField) | declared; must match subject+body |
**EmailTemplateTranslation**: `subject CharField(200), body Text`. Publish rejected when placeholders differ.
Emails are sent in the recipient's language (fallback per ADR-026).

