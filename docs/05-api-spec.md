# 05 — API Specification

Binding contract for web now and Flutter later. drf-spectacular output (`openapi.yaml`) must match this document.

## 1. Conventions

### 1.1 Base & versioning
- Base: `https://<domain>/api/v1/` (same origin as the website, ADR-024 technical boundary and ADR-037 design). Web sign-in uses allauth's
  server-rendered pages at `/accounts/`; allauth headless `app` endpoints (`/_allauth/app/v1/`) are for Flutter later.
- Additive changes only within v1. Removing/renaming a field or enum value = v2 (ADR required).
- Response header `X-API-Version: 1`. Request ID: accept `X-Request-ID` or generate; echo it back.

### 1.2 Subjects & auth
- Authenticated user: Django session cookie `ta_session` (+ `csrftoken`; unsafe methods send `X-CSRFToken`).
- Guest: cookie `ta_guest` (ADR-005). If neither exists, public GET endpoints still work; try-on endpoints return
  `401 SUBJECT_REQUIRED` → client calls `POST /guest/session` first.
- Staff-only endpoints under `/api/v1/admin/...` require `is_staff`, MFA-verified session, and the role in `09` §3.
- Language/currency/country of a request: resolved as in ADR-025/ADR-027. API clients may pass `?lang=`,
  `?currency=`, `?country=` (enabled codes only; invalid → 400 VALIDATION_ERROR). Responses carry
  `Content-Language`. Translated fields are returned in the resolved language with fallback (ADR-026).

### 1.3 Errors (every non-2xx)
```json
{ "error": { "code": "QUOTA_EXCEEDED", "message": "You have used all try-ons for today.",
  "fields": {"email": ["Enter a valid email."]}, "retryable": false,
  "trace_id": "4bf92f3577b34da6", "details": {"feature": "TRYON_LIVE", "resets_at": "2026-10-01T00:00:00Z"} } }
```
Implemented once in `core.api.exceptions.handler`. Error code registry (only these codes; add via ADR):

| HTTP | Codes |
|---|---|
| 400 | VALIDATION_ERROR, INVALID_STATE_TRANSITION, UPLOAD_INVALID |
| 401 | NOT_AUTHENTICATED, SUBJECT_REQUIRED, MFA_REQUIRED, REAUTH_REQUIRED |
| 402 | PAYMENT_REQUIRED |
| 403 | PERMISSION_DENIED, EMAIL_NOT_VERIFIED, ENTITLEMENT_DENIED, CONSENT_REQUIRED, GUEST_LIMIT_SIGNUP_REQUIRED |
| 404 | NOT_FOUND |
| 405 | METHOD_NOT_ALLOWED (ADR-029) |
| 406 | NOT_ACCEPTABLE (ADR-029) |
| 409 | CONFLICT, IDEMPOTENCY_KEY_REUSED, ALREADY_EXISTS |
| 410 | EXPIRED |
| 415 | UNSUPPORTED_MEDIA_TYPE (ADR-029) |
| 422 | UNSUPPORTED_PRODUCT, UNSUPPORTED_GARMENT |
| 429 | RATE_LIMITED, QUOTA_EXCEEDED |
| 500 | INTERNAL_ERROR (ADR-029) |
| 503 | SERVICE_UNAVAILABLE, FEATURE_DISABLED |
Object not owned by caller → **404** (never 403) to avoid leaking existence.

### 1.4 Pagination (cursor)
Request `?cursor=<opaque>&limit=24` (max 60). Response:
```json
{ "results": [ ... ], "next_cursor": "cD0yMDI2...", "has_more": true }
```

### 1.5 Filtering/sorting
Query params snake_case. Multi-value as repeated params (`?color=BLACK&color=RED`). Sort `?sort=newest|price_asc|price_desc|relevance`.

### 1.6 Idempotency
`Idempotency-Key` header (UUID) **required** on: `POST /tryon/jobs`, `POST /tryon/jobs/{id}/variant`,
`POST /tryon/sessions`, `POST /billing/checkout`, `POST /admin/assets/generate`. Stored 24h (model
`IdempotencyRecord`); replay returns the original response with header `Idempotent-Replayed: true`.

### 1.7 Caching
Public catalog GETs: `ETag` + `Cache-Control: public, max-age=60, stale-while-revalidate=300`. Personalized
responses: `Cache-Control: private, no-store`. Cached website pages vary by language and display currency
(cache key: path + language + currency + country; `Vary: Cookie, Accept-Language`).

### 1.8 Common shapes
```json
"money": {"amount": "129.99", "currency": "USD"}   // always the original currency; no conversion in the API
"media": {"id": "med_...", "url": "https://cdn.../x.webp", "width": 1200, "height": 1600, "role": "PRIMARY"}
"brand_ref": {"id": "brd_...", "slug": "example-brand", "name": "Example Brand"}
"category_ref": {"id": "cat_...", "slug": "dresses", "path": "clothing/dresses", "kind": "CLOTHING"}
```

### 1.9 Rate limits (DRF throttles, Redis)
| Scope | Limit |
|---|---|
| anon catalog | 120/min per IP prefix |
| guest session create | 10/hour per IP prefix |
| login | 5/min per IP prefix, 10/hour per email hash |
| tryon sessions | 30/hour per subject |
| tryon jobs | 20/hour per subject |
| events batch | 60/min per subject |
| redirect /r/ | 60/min per IP prefix |

---

## 2. Endpoints

Legend — Auth: P public, S subject (user or guest), U user, V verified user, A staff (role). Idem = Idempotency-Key.

### 2.1 System
| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/health/live` | P | 200 always if process up |
| GET | `/health/ready` | P | checks DB, Redis, storage |
| GET | `/meta` | P | `{api_version, min_web_version, features:{vton_enabled, ...}}` |
| GET | `/bootstrap` | P | `{languages:[{code, name, native_name, direction}], currencies:[{code, name, symbol, minor_units, symbol_position}], countries:[{code, name, default_language, default_currency}], default_language, default_currency, viewer:{language, currency, country}}` — enabled only |

### 2.2 Guest
| Method | Path | Auth | Notes |
|---|---|---|---|
| POST | `/guest/session` | P | Creates or refreshes guest; sets `ta_guest`. 200 `{id, expires_at}`. Body `{captcha_token?}`: a risky new guest (switch `guest_captcha`) gets 400 VALIDATION_ERROR `fields.captcha_token` + `details.captcha {provider: "turnstile", site_key}`, then retries with the Turnstile token |
| GET | `/guest/entitlements` | S(guest) | same shape as `/me/entitlements` |

### 2.3 Auth (django-allauth)
Web: allauth server-rendered views under `/accounts/` (signup, login, logout, email verify, password reset,
Google, reauthenticate, sessions, MFA), templates styled by the original storefront system (ADR-024 technical boundary, ADR-037).
Flutter (later): allauth headless `app` client endpoints as provided by the installed version (verify paths
against its OpenAPI).
Post-login hook (adapter) calls `accounts.services.merge_guest_into_user(request)`.

### 2.4 Account & privacy
| Method | Path | Auth | Notes |
|---|---|---|---|
| GET/PATCH | `/me` | U | `{id, email, display_name, locale, timezone, display_currency, email_verified}` |
| GET | `/me/consents` | S | current state per purpose: `[{purpose, granted (null = never asked), policy_version, current_policy_version, up_to_date, recorded_at}]` |
| POST | `/me/consents` | S | `{purpose, granted, policy_version}` → new ConsentRecord |
| POST | `/me/data-requests` | U + reauth | `{type: EXPORT|DELETION}` |
| GET | `/me/data-requests` | U | list |

### 2.5 Catalog (public)
| Method | Path | Notes |
|---|---|---|
| GET | `/home` | featured brands, new arrivals strip, category tiles, banners (from SiteSetting.homepage_config) |
| GET | `/brands` | `?q=&tier=&letter=` A–Z; paginated |
| GET | `/brands/{slug}` | brand + categories with listable products and their counts (`categories[{id, slug, path, name, kind, count}]`); staff hide one with `BrandCategory.is_visible=false` |
| GET | `/brands/{slug}/new-arrivals` | products; filters as `/products` |
| GET | `/categories` | tree `[{id, slug, path, name, kind, children[]}]` |
| GET | `/products` | filters: `brand, category (path), q, color, size, gender, price_min, price_max, currency, in_stock, tryon_mode, new_arrivals=true, sort` |
| GET | `/products/{slug}` | PDP (below) |
| GET | `/products/{id}/tryon-config` | S; `?variant=var_...&device=MOBILE|DESKTOP` |
| GET | `/search/suggest` | `?q=` (≥ 2 chars) top 8: `{brands:[brand_ref], products:[{id, slug, title, brand, image}]}`, brands whose name starts with q first |
| GET | `/pages/{slug}` | ContentPage in the resolved language `{slug, title, body_html, policy_version}` |

Country rule (ADR-027): every product-returning endpoint (lists, search, suggest, home, brand new-arrivals,
recommendations, favorites/looks items) returns only products available in the viewer country;
`/products/{slug}` and `tryon-config` return **404** for an unavailable product. Brand endpoints always return
ACTIVE brands; their category counts are per viewer country. Unknown viewer country → no filtering.

Product list item:
```json
{ "id": "prd_...", "slug": "example-brand-linen-shirt-a1b2c3", "title": "Linen Shirt",
  "brand": {"id":"brd_...","slug":"example-brand","name":"Example Brand"},
  "category": {"id":"cat_...","slug":"shirts","path":"clothing/shirts","kind":"CLOTHING"},
  "price": {"amount":"49.90","currency":"USD"}, "compare_at": null, "in_stock": true,
  "image": {"id":"med_...","url":"...","width":800,"height":1067,"role":"PRIMARY"},
  "tryon": {"mode":"PHOTO_GENERATIVE","beta":true}, "is_new": true, "colors": ["BLUE","PINK"] }
```
PDP adds: `description, gender, attributes, media[], variants[{id, color_name, color_family, color_hex, size_label,
in_stock, price, media_ids[]}], offers_checked_at, price_notice, tryon {mode, beta, instructions_key,
requires_consent: ["CAMERA_LIVE"]|["PHOTO_UPLOAD"]}, buy {redirect_url: "https://<domain>/r/<token>", merchant_domain}`.
List `price` is the product's best fresh offer (in stock first,
then cheapest); `price_min/price_max` filter offers in `currency` (default: the viewer's display currency).
`q` uses the search vector (`websearch` syntax) with a trigram word-similarity fallback for typos; `sort` defaults
to `relevance` with `q`, else `newest`.

tryon-config (LIVE_3D):
```json
{ "mode": "LIVE_3D", "kind": "GLASSES", "asset_version": "asv_...",
  "glb_url": "https://cdn.../asv_x_low.glb", "lod": "low",
  "calibration": { "anchor":"NOSE_BRIDGE","real_width_mm":142.0,"scale_factor":1.0,
                   "offset_m":[0,-0.004,0.012],"rotation_deg":[0,0,0],"occluder":"HEAD_V1" },
  "materials": [{"variant":"var_...","overrides":{"Frame":{"base_color":"#1A1A1A"}}}],
  "disclaimer_key": "tryon.disclaimer.live", "tracker_model_url": "https://cdn.../face_landmarker.task" }
```
If not available: `{"mode":"NONE","fallback":"VIEWER_360|GALLERY"}`.

### 2.6 Live try-on
| Method | Path | Auth | Idem | Notes |
|---|---|---|---|---|
| POST | `/tryon/sessions` | S | yes | `{product, variant, device_class}` → checks consent CAMERA_LIVE + entitlement, reserves 1 TRYON_LIVE → `201 {id, reservation_expires_at}`; errors CONSENT_REQUIRED, ENTITLEMENT_DENIED, QUOTA_EXCEEDED, GUEST_LIMIT_SIGNUP_REQUIRED |
| POST | `/tryon/sessions/{id}/rendered` | S | – | first stable render → COMMIT |
| POST | `/tryon/sessions/{id}/end` | S | – | `{status: COMPLETED|ABANDONED|FAILED, failure_reason?, avg_fps?}`; FAILED before render → RELEASE |
| POST | `/tryon/alignment-reports` | P | – | `{asset_version, device_class, reason}` "doesn't look right" from the mirror → 201; no image |


tryon-config (Phase 9): `mode: LIVE_2D` returns `sprite_url` and `size_mm {width, height}` instead of GLB URLs;
`?tier=LOW` always gets the light model; a kind switched off returns NONE (2D) or VIEWER_360 (3D).
tryon-config (Phase 7) also returns `glb_urls {low, high}`, `tracker` (`face`|`hand`), `tracker_model_url` and
`live {stable_frames, min_confidence, fps_floor, low_fps_seconds, smoothing {min_cutoff, beta}, camera_fov_deg,
anchor_points_mm, head_size_mm, head_centre_mm, wrist_size_mm, finger_width_mm}` — all edited in the console.

### 2.7 Photo try-on (VTON)
| Method | Path | Auth | Idem | Notes |
|---|---|---|---|---|
| POST | `/tryon/uploads` | S | – | `{content_type, bytes, reuse_allowed}`; requires PHOTO_UPLOAD consent → `{id, upload_url, upload_headers, expires_at}` (signed PUT, max 10 MB, jpeg/png/webp) |
| POST | `/tryon/uploads/{id}/complete` | S | – | triggers validation task → status VALIDATED/REJECTED |
| GET | `/tryon/uploads/{id}` | S | – | status |
| DELETE | `/tryon/uploads/{id}` | S | – | deletes object + cascades results |
| POST | `/tryon/jobs` | S | yes | `{upload, product, variant}` → reserves TRYON_PHOTO; if cached result for (upload, variant) returns it without charge → `202 {id, status}` |
| GET | `/tryon/jobs/{id}` | S | – | `{id, status, progress, error_code?, result?: {id, url (signed 5 min), urls + views (the front, then the back when the console asks for it; ADR-040), expires_at}}` |
| POST | `/tryon/jobs/{id}/variant` | S | yes | `{variant}` color switch → new job (same rules) |
| POST | `/tryon/jobs/{id}/cancel` | S | – | QUEUED/RUNNING → CANCELED + RELEASE |
| DELETE | `/tryon/results/{id}` | S | – | delete result object |
| GET | `/me/tryon-history` | U | – | sessions + results within HISTORY_DAYS |
Polling guidance: client polls every 2 s up to 60 s, then every 5 s.
Phase 8 notes: while `vton_enabled` is off every endpoint above returns `503 FEATURE_DISABLED` except the DELETEs
(people can always remove their photos). Admission control returns `503 FEATURE_DISABLED` with
`details {reason: busy|daily_cap, retry_after_seconds}`. An expired upload → `410 EXPIRED`. Another subject's
upload/job/result → 404. A product whose category `garment_type` is NONE, or with no usable garment image or
transform rights → `422 UNSUPPORTED_GARMENT`. `GET /tryon/jobs/{id}` also returns `variant`.

### 2.8 Plans, entitlements, dashboard
| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/plans` | P | public PAID/FREE plans: `[{code, name, marketing, prices[{id, money, interval}], features[{key, value}]}]` |
| GET | `/me/entitlements` | S | `{plan:{code,name,audience}, features:{TRYON_LIVE:{limit, used, reserved, remaining, resets_at}, ...}, brands:"ALL"|[...], categories:"ALL"|[...]}` |
| GET | `/guest/entitlements` | S | same shape as `/me/entitlements` (the app calls it before sign-in) |
| GET | `/me/usage` | U | per feature per window |
| GET | `/me/dashboard` | U | plan, renewal/cancel date, entitlements summary, recent try-ons, saved counts, invoices summary |

### 2.9 Billing
| Method | Path | Auth | Idem | Notes |
|---|---|---|---|---|
| POST | `/billing/checkout` | V | yes | `{price}` → `{checkout_url, provider}` |
| POST | `/billing/portal` | U | – | `{portal_url}` if provider supports; else 503 FEATURE_DISABLED |
| POST | `/subscription/cancel` | U + reauth | – | at period end |
| POST | `/subscription/change` | U + reauth | – | `{price}` effective per provider policy |
| POST | `/subscription/resume` | U | – | undo a cancel before the period ends |
| GET | `/me/invoices` | U | – | paginated |
| POST | `/billing/webhooks/{provider}` | provider signature | – | raw body; always 200 after durable insert |

### 2.10 Engagement
| Method | Path | Auth | Notes |
|---|---|---|---|
| GET/POST | `/favorites` | S | POST `{product, variant?}`; limit FAVORITES_MAX |
| DELETE | `/favorites/{product_id}` | S | |
| GET/POST | `/looks` | S | POST `{title, items:[{product, variant?}]}` ≤ 8 items; limit SAVED_LOOKS_MAX |
| GET/PATCH/DELETE | `/looks/{id}` | S | |
| GET/PUT | `/me/style-profile` | U | |
| POST | `/me/style-profile/reset` | U | |
| GET | `/recommendations` | S | `?context=home|pdp&product=` → `[{product, reason_code, reason_text}]` |

Phase 10 notes: `/favorites` and `/looks` items are `ProductListItem` (only products available in the viewer
country); POST `/favorites` is idempotent (201 with the stored row). Over FAVORITES_MAX / SAVED_LOOKS_MAX a guest gets
`GUEST_LIMIT_SIGNUP_REQUIRED`, a user `QUOTA_EXCEEDED` (`ENTITLEMENT_DENIED` when the limit is 0). `/me/style-profile`
without a signed-in user → `NOT_AUTHENTICATED`. `/recommendations` returns `[]` while `recommendations_enabled` is off;
`reason_code` ∈ SAVED_SIMILAR_COLOR, IN_BUDGET, SIZE_AVAILABLE, NEW_ARRIVAL, POPULAR_IN_CATEGORY, COMPLETES_LOOK and
`reason_text` is its localized text (`engagement.reason.<code>`).

### 2.11 Analytics
`POST /events/batch` (S or P with anonymous session id): `{events:[{event_id, name, occurred_at, product?, brand?,
properties{}}]}` max 50 per batch; dedupe by event_id; requires ANALYTICS consent for non-essential events
(essential: TRYON_QUALITY, OUTBOUND_CLICK are legitimate-interest, pseudonymous).

### 2.12 Affiliate
`GET /r/{token}` (same origin, not under /api/v1): validate signature+age → load offer → verify destination
domain ∈ source.allowed_domains and https → offer ships to viewer country (ADR-027; unknown country passes) → create AffiliateClick → `302` to affiliate_url or product_url.
Invalid/expired → 302 to web `/redirect-error`.

### 2.13 Staff/admin APIs (deferred — ADR-023)
| Method | Path | Role | Notes |
|---|---|---|---|
| POST | `/admin/assets/generate` | Product Admin | `{product, media?}` Idem |
| POST | `/admin/asset-versions/{id}/approve` | Asset Reviewer | `{checklist, notes}` |
| POST | `/admin/asset-versions/{id}/reject` | Asset Reviewer | `{reason, send_to_artist:bool}` |
| POST | `/admin/asset-versions/{id}/publish` | Asset Reviewer | HUMAN_APPROVED → PUBLISHED |
| POST | `/admin/assets/{id}/rollback` | Asset Reviewer | `{to_version}` |
| POST | `/admin/sources/{id}/run` | Product Admin | `{kind}` manual run |
| POST | `/admin/sources/{id}/pause` / `resume` | Product Admin | |
| POST | `/admin/plans/{code}/versions/{v}/publish` | Super Admin + reauth | |
| GET | `/admin/plans/{code}/preview?user=usr_...&at=` | Super Admin | effective entitlements |
| POST | `/admin/partners/{id}/reports` | Partner Manager | `{period_start, period_end}` |
| POST | `/admin/sources/{id}/migrate` | Super Admin | `{target_source}` |
All CRUD and these actions are done in the control console (`/control/`), which calls the same services
directly. These endpoints are built only when a non-browser client needs them; their roles/rules are binding
for the console actions too.
