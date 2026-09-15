# Architecture decision records

SUPERSEDED where conflicting: revision-2.md selects supplied Rizz/Pixio Django
templates, custom admin and database-managed languages/currencies.

All decisions below are proposed for pilot review unless described as existing.

## ADR-001: modular monolith and web client

Existing Django/DRF core remains the business authority. Recommend Next.js with
TypeScript for the public web/PWA, as specified by the detailed roadmap; Django
admin plus selected custom staff screens manage operations. Keep the feasibility
lab framework-independent so its tracking code can be reused. This adds a Node
build/deployment process; Django templates remain a viable lower-complexity
alternative if the owner changes the frontend decision before Phase 1.
Do not build Flutter screens in current phases. Separate catalog, assets,
ingestion, accounts, billing, subscriptions, tryon and affiliate module ownership.

## ADR-002: authentication

Same-origin web API through reverse proxy; HttpOnly Secure SameSite cookies and
CSRF on unsafe requests. Admin MFA and least-privilege roles enter Phase 2.
Future mobile: short-lived access tokens, rotating refresh families, reuse
detection and device secure storage. UUIDs do not replace ownership checks.

## ADR-003: storage and region

S3-compatible interface with separate approved-public and private-photo buckets.
Private inputs/results use expiring signed access and explicit expiry. Local
emulator chosen during Phase 1; provider and cloud region PENDING market,
residency, budget and latency evidence. PostgreSQL is durable business state;
Redis caches/queues are reconstructible. Avoid selecting paid infrastructure
until the owner confirms budget and entity requirements.

## ADR-004: payments

Provider-neutral adapter: create_checkout, fetch_subscription, verify_event,
cancel_subscription, refund and reconcile. Unique (provider,event_id) inbox,
idempotent processing, latest-state reconciliation and immutable price versions.
Browser return never grants paid access. Provider PENDING business eligibility.
Free pilot can be evaluated separately; paid launch remains gated.

## ADR-005: API contract

Owner update 2026-09-16: launch in PK, IN, US, GB and BR, with worldwide expansion.
Proposed Market configuration owns enabled state, default locale/currency and
merchant availability. Candidate defaults: PK/PKR, IN/INR, US/USD, GB/GBP, BR/BRL;
locales require owner confirmation. Preserve each offer's actual currency and
market; filter by eligibility rather than converting prices implicitly. Country
selection is distinct from language and legal business country. Each market has
its own rights/payment/readiness gate. No worldwide availability promise until
those market records are approved.

Use /api/v1/ and trailing slashes consistently. Public IDs UUIDv4, slugs for
presentation only. Existing internal user integer IDs stay private. UTC ISO8601
timestamps, decimal money strings and ISO currency; never silently convert money.
Locale explicit with documented default once market is approved. Cursor ordering
uses (created_at,id); define permitted filters and bounded page size per endpoint.
Problem errors use code, message, field_errors, trace_id, retryable and HTTP status.
Idempotency keys on checkout, job creation and quota reservation: scope by actor
and operation, persist request hash/result, conflict on mismatched reuse, atomic
reservation; proposed replay window 24 hours. Longer provider event deduplication
is a separate billing retention decision. Private responses no-store; public
catalog ETag/Cache-Control only after source freshness rules are defined.

## ADR-006: AR and model governance

MediaPipe Face Landmarker in browser plus Three.js GLB rendering. Prototype
measures synchronous inference cost; worker isolation is required before the
production performance gate. No camera frames or landmarks leave the device.
Prototype overlay is approximate and must not be presented as calibrated fit.
Model files require recorded source, checksum and separate weight-license review.
Open-source code does not establish rights to all model weights or merchant media.

References checked 2026-09-15:
- https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker/web_js
- https://threejs.org/docs/pages/GLTFLoader.html
- https://threejs.org/docs/pages/WebGLRenderer.html
