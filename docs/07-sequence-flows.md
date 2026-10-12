# 07 — Sequence Flows

Step-by-step runtime behaviour. Implement in this order of calls. Names refer to services in `13` §3.

## F1. Guest first visit → browse
```mermaid
sequenceDiagram
  participant B as Browser
  participant W as Django website view
  participant S as catalog/localization selectors
  participant A as API (/api/v1)
  B->>W: GET /
  W->>S: home data + language/currency resolution (page cache per language+currency)
  S-->>W: featured brands, new arrivals, categories
  W-->>B: HTML (original storefront template)
  B->>A: POST /api/v1/guest/session (only when user clicks Try On or Favorite)
  A-->>B: 200 + Set-Cookie ta_guest
```
Guest session is created lazily (not on every page view).

## F2. Live glasses try-on (guest or user)
```mermaid
sequenceDiagram
  participant B as Browser
  participant E as Try-on engine (worker)
  participant A as API
  participant C as CDN
  B->>A: GET /products/{id}/tryon-config?variant&device
  A-->>B: glb_url, calibration, materials, tracker_model_url
  B->>B: show consent sheet (CAMERA_LIVE) if not granted
  B->>A: POST /me/consents {CAMERA_LIVE, granted:true}
  B->>A: POST /tryon/sessions (Idempotency-Key)
  A->>A: entitlements.decide + usage.reserve (row lock)
  A-->>B: 201 session id  (or 403 GUEST_LIMIT_SIGNUP_REQUIRED → signup wall)
  B->>B: getUserMedia (user gesture)
  alt permission denied
    B->>A: POST /tryon/sessions/{id}/end {FAILED, PERMISSION_DENIED}
    A->>A: usage.release
  end
  B->>C: fetch GLB + face_landmarker.task (cached)
  B->>E: frames (ImageBitmap) 
  E-->>B: landmarks + facial transform matrix
  B->>B: plugin.computeTransform → smoothing → render with head occluder
  B->>A: POST /tryon/sessions/{id}/rendered (first stable 15 frames)
  A->>A: usage.commit
  B->>A: POST /events/batch (TRYON_RENDERED, TRYON_QUALITY fps/confidence)
  B->>B: color swatch → material swap (no API call except event)
  B->>A: POST /tryon/sessions/{id}/end {COMPLETED, avg_fps}
```
No image, landmark or video data is ever sent in any request.

## F3. Dress photo try-on (camera-guided) + color switch
```mermaid
sequenceDiagram
  participant B as Browser
  participant A as API
  participant S as Storage (private-uploads)
  participant Q as Celery gpu-vton
  participant G as InferenceProvider
  B->>A: consent PHOTO_UPLOAD (+ PHOTO_REUSE optional)
  B->>B: PoseLandmarker guidance: full body, distance, arms apart → 3s countdown → capture JPEG
  B->>A: POST /tryon/uploads {content_type, bytes, reuse_allowed}
  A-->>B: signed PUT url
  B->>S: PUT image
  B->>A: POST /tryon/uploads/{id}/complete
  A->>Q: validate_upload (magic bytes, size, EXIF strip, malware scan, person check)
  B->>A: POST /tryon/jobs {upload, product, variant} (Idempotency-Key)
  A->>A: cache hit (upload,variant)? → return result, no charge
  A->>A: entitlements.decide(TRYON_PHOTO) + usage.reserve
  A->>Q: run_vton_job(job_id)
  A-->>B: 202 {job id, QUEUED}
  Q->>G: vton(person signed GET, garment signed GET, output signed PUT)
  G-->>Q: ok + model_version + gpu_seconds
  Q->>A: job SUCCEEDED, TryOnResult, usage.commit
  B->>A: GET /tryon/jobs/{id} (poll)
  A-->>B: result signed URL (5 min)
  B->>A: POST /tryon/jobs/{id}/variant {variant: pink} → same flow from cache check
```
Failure: technical error → FAILED + usage.release + user message "try again"; unsupported garment/pose → message
with guidance, product media fallback.

## F4. Signup / login with guest merge
1. User on signup wall submits allauth signup (or Google redirect).
2. allauth adapter `post_login` → `accounts.services.merge_guest_into_user(request.user, guest_from_cookie)`.
3. In one transaction: UPDATE favorites/looks/sessions/uploads/results/usage counters subject GUEST→USER
   (conflicts: keep user rows), mark guest `merged_into`, delete `ta_guest` cookie, audit.
4. Idempotent: second call sees `merged_into` and returns.
Guest usage counters are **not** added to the user's Free limits (user gets fresh Free window) — the guest's
consumed count only prevents re-creating a new guest immediately.

## F5. Ingestion run (scheduled)
```mermaid
sequenceDiagram
  participant Beat
  participant Q as Celery ingestion
  participant Sp as Scrapy spider / feed adapter
  participant DB
  Beat->>Q: sync_source(source_id, kind)
  Q->>Q: lock("source:{id}") else skip
  Q->>DB: check status ACTIVE + policy approved
  Q->>DB: ImportRun RUNNING
  Q->>Sp: run (subprocess CrawlerProcess) with source settings
  Sp-->>Q: RawProductItem stream (JSONL)
  loop each item
    Q->>DB: SourceProductRecord (skip if same hash)
    Q->>Q: normalize (category map, color family, currency, size, dimensions)
    alt invalid
      Q->>DB: DeadLetterRecord
    else valid
      Q->>DB: upsert Product/Variant/Offer/Media (transaction)
      Q->>Q: quality.score → transition product
      Q->>Q: source text changed? → enqueue localization.translate_content (ADR-026)
    end
  end
  Q->>DB: ImportRun SUCCEEDED/PARTIAL + counts + http_stats
  Q->>Q: auto-pause check (403/429 ratio), alerts, enqueue media + asset candidates
```

## F6. Asset Factory
1. Staff clicks "Generate 3D" or nightly task selects candidates (category supports LIVE_3D/VIEWER_360, has
   CLEAN_PRODUCT image, required dimensions present, `media_transform_allowed=true`, no active asset).
2. `AssetGenerationJob` QUEUED (idempotent key = product+media sha).
3. `assets` queue: BG_REMOVAL (gpu-service `/v1/bg-remove` or local rembg) → GENERATING (`gpu-3d`,
   `/v1/image-to-3d`, TRELLIS.2 registered in ModelRegistry) → SCALING (fit bounding box to dimensions; glasses:
   replace temples with template) → VALIDATING (validators list in phase-06) → optimize + LOD + thumbnails.
4. Create `AssetVersion` DRAFT → AUTO_VALIDATED or REJECTED.
5. Reviewer queue in `/control/assets/review/`: side-by-side photo vs 3D (model-viewer), checklist → approve → publish.
6. Publish: copy GLBs to `public-assets`, set `active_version`, recompute `Product.tryon_mode`, purge CDN path.

## F7. Checkout and webhook
1. `POST /billing/checkout {price}` (verified email) → provider adapter `create_checkout` → `CheckoutAttempt` → URL.
2. User pays on provider page → returns to `/account/billing/return/` (UI shows "confirming…" and polls `/me/entitlements`).
3. Provider → `POST /billing/webhooks/{provider}` → verify → insert PaymentEvent (unique) → 200.
4. `billing` queue: `process_payment_event` → `fetch_subscription` from provider → upsert Subscription with
   `provider_updated_at` guard → state transition → invalidate entitlement cache → email receipt.
5. Nightly `reconcile_provider` compares provider list vs local.

## F8. Affiliate redirect
PDP renders `buy.redirect_url` (token minted server-side per render, 24h). `GET /r/{token}` → verify →
allowlist check → offer ships to viewer country (ADR-027) → AffiliateClick → 302. Web shows interstitial-less redirect; disclosure text is on PDP.

## F9. Account deletion
`POST /me/data-requests {DELETION}` + reauth → VERIFIED → task: cancel subscription at provider (at period end
not allowed for deletion → immediate cancel) → delete storage objects → anonymise → COMPLETED email to address
before anonymisation. SLA 30 days, target 72 h.

## F10. Source takedown
Brand requests removal → Partner Manager sets source `TAKEN_DOWN` → task hides all products of source
(status ARCHIVED, reason TAKEN_DOWN), unpublishes assets derived from its media, purges CDN, records evidence.
SLA 24 h. Console: source page "Take down" (reason + evidence, re-auth); brand page "Take down this brand" = brand
TAKEN_DOWN (hidden at once) + every source of the brand taken down. IMPORTED/VALIDATED products pass through REVIEW
to ARCHIVED (docs/06). The task waits for a running import of the source (lock) and retries for ~25 h.
Separate, reversible (founder 2026-10-01): brand page "Archive all products" (Product Admin) archives every product
of the brand at once and pauses its ACTIVE sources; products are restored one by one, sources resumed by staff.

## F11. Content translation (ADR-026)
1. Trigger: a Brand/Category/Product/Plan/ContentPage/EmailTemplate source text is created or changed
   (`source_hash` differs), a language is enabled, or staff click "Translate missing".
2. `transaction.on_commit` → task `localization.translate_content(owner_type, owner_public_id)` on `default`.
3. Task: skip if switch `auto_translate` off → for each enabled language ≠ source language: MANUAL row exists?
   → mark `is_outdated` if hash differs, never overwrite; else call `TranslationProvider.translate` (batched,
   retries with backoff) → upsert MACHINE row with new `source_hash` → PUBLISHED if
   `LocalizationSettings.auto_publish_machine` else DRAFT → rebuild product `search_vector` → purge page cache.
4. Control console "Translation review" lists DRAFT and outdated rows per language for staff to edit/publish.

## F12. Viewer country and availability (ADR-027)
1. Middleware resolves viewer language, currency and country (ADR-025/027) once per request.
2. Every product selector applies `catalog.selectors.available_in(qs, country)`; PDP/tryon-config of an
   unavailable product → 404 page "not available in your country" with a link to the brand.
3. Country switcher (header) sets `ta_country` (and `User.country` when signed in); page reloads under the same
   language prefix.
