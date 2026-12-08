# 01 — System Design Document

| Field | Value |
|---|---|
| Title | TryAnything AI — Platform System Design |
| Author / owner | Muhammad Ali Shah |
| Implementers | Claude Code (under founder review) |
| Status | Approved (open items listed in §9) |
| Last updated | 30 Sep 2026 |
| Related | Roadmap v2.0, Blueprint v2, `docs/adr/*` |

## 1. Context and scope

TryAnything AI is a **global B2C subscription SaaS** where shoppers browse many fashion brands (luxury,
international, regional), try products virtually, and buy on the brand's own website via tracked affiliate links. The platform
does **not** sell products or take orders.

Initial product data comes from **allowed** scraping and affiliate feeds; later, brands become partners and supply
data through official APIs. Market: worldwide. Default language English and default currency USD; staff add
languages and currencies from the control console (ADR-025).

In scope now: responsive website/PWA (original TryAnything AI Django templates, ADR-037), custom control console (Rizz design, not
Django admin), versioned REST API (mobile-ready), background
workers, GPU inference boundary.
Out of scope now: Flutter app, native AR, merchant checkout, retailer self-serve portal, live 3D clothing with cloth simulation (live 2D clothing is in scope, ADR-032).

## 2. Goals

- G1. A guest can open the site, browse Brand → Category → New Arrivals → Product, and try a supported product
  without signing up (limited).
- G2. Live try-on for glasses (3D, side view with occlusion) and later watch/earrings runs in real time in the
  browser at ≥24 FPS on supported devices, with **no frames leaving the device**.
- G3. Dress try-on is **live**, like every other product (ADR-032): the shopper steps back and the dress follows
  her body in the camera in real time on her own device (≥24 FPS, no frames leave the device); colour swatches
  swap instantly. Optional later: an "HD photo" generated on a server GPU (ADR-014 flow, ≤20 s p95).
- G4. Product photos can become 3D assets through an automated pipeline, with mandatory human approval.
- G5. Plans (Guest/Free/Paid), limits, brand/category access and prices are fully admin-configurable; every
  access decision is server-side and atomic.
- G6. Catalog ingestion is idempotent, legal (policy-gated), polite (scheduled, throttled), and migratable to
  partner APIs without breaking product IDs.
- G9. Every enabled language covers the whole site; every viewer sees only products that ship to their
  country; all business values are editable in the control console (ADR-023/026/027).
- G7. One API contract (`/api/v1`, OpenAPI) serves web now and Flutter later.
- G8. Brands can be shown aggregate performance reports to support partnerships.

## 3. Non-goals

- Live 3D / 360° clothing, cloth simulation, body avatars (live clothing is a 2D garment layer, ADR-032).
- Exact physical fit or size guarantees.
- Per-minute scraping, anti-bot bypass, scraping without a recorded policy.
- Automatic publication of AI-generated 3D.
- Face recognition, identity templates, storing landmarks.
- Merchant-of-record checkout, order management, returns.
- Multi-tenant brand workspaces (deferred).
- Microservices beyond the defined containers.
- Mobile app code.

## 4. Overview of the design

A **modular monolith** (Django + DRF) owns all business rules and data. It is surrounded by:

- a **server-rendered website** (original TryAnything AI design, SEO by default) with plain JavaScript
  modules for the try-on engine and other interactive parts (ADR-024),
- a **custom control console** at `/control/` (Rizz design) through which staff control everything (ADR-023),
- **Celery workers** split by queue (ingestion, assets, gpu dispatch, notifications, analytics, billing),
- a **GPU inference boundary** (`InferenceProvider` interface → self-hosted `gpu-service` or commercial API),
- **PostgreSQL** (system of record + search), **Redis** (broker, cache, locks), **S3 storage + CDN**.

Live AR is a **client-side engine** (MediaPipe Tasks in a Web Worker + Three.js). The backend only serves the
asset and calibration (`tryon-config`) and records anonymous quality metrics.

Live dress try-on is the same client-side engine with a body tracker: a garment layer (transparent image +
anchor points), prepared once per product and approved by a person, is warped onto the body every frame
(ADR-032). The GPU is needed only in batches when new products arrive (garment layers and 3D drafts); a
token-protected runner API lets any GPU runner (notebook, rented GPU, own server) do that work.

The optional HD photo (dress VTON) is an **asynchronous job**: browser uploads a consented photo directly to private storage via a
signed URL, creates a job (idempotent, credit reserved), polls status, receives a signed result URL.

See `02-c4-architecture.md` for diagrams and `07-sequence-flows.md` for runtime flows.

## 5. Module map (Django apps)

| App | Owns | Must not own |
|---|---|---|
| `core` | base models, public IDs, errors, pagination, idempotency, audit, feature flags, storage helpers | domain logic |
| `accounts` | User, sessions meta, GuestSession, ConsentRecord, DataRequest, guest→user merge | billing, GPU |
| `catalog` | Brand, Category, BrandCategory, Product, Variant, Offer, ProductMedia, ProductDimension, search | scraping/parsing |
| `ingestion` | MerchantSource, SourcePolicy, ImportRun, SourceProductRecord, DeadLetterRecord, spiders, normalizers | publication decisions |
| `assets` | TryOnAsset, AssetVersion, MaterialVariant, AssetGenerationJob, QAReview, validators | user identity |
| `subscriptions` | Plan, PlanVersion, PlanPrice, FeatureDefinition, entitlements, UsageCounter/Ledger, AccessOverride | webhook parsing |
| `billing` | GatewayConfig, BillingCustomer, Subscription sync, Invoice, PaymentEvent, Refund, provider adapters | access decisions |
| `tryon` | TryOnSession, VtonUpload, TryOnJob, TryOnResult, retention | affiliate |
| `affiliate` | redirect tokens, AffiliateClick, Conversion | checkout |
| `engagement` | Favorite, SavedLook(+Item), StyleProfile, recommendations | raw camera data |
| `analytics` | Event intake (allowlisted), aggregates | PII |
| `partners` | BrandPartner, PartnerAgreement, BrandReport, source migration | individual user data |
| `localization` | Language, Currency, CurrencyRate, Country, TranslationKey, Translation, LocalizationSettings; language/currency/country resolution, money display, TranslationProvider | catalog/billing data |
| `content` | ContentPage, EmailTemplate and their translations (legal/info pages, all email text) | sending logic |
| `website` | public server-rendered pages (original TryAnything AI templates) — views/templates only | models of its own |
| `control` | the staff control console (Rizz templates): every CRUD screen, review queue, ops dashboard — views/forms/templates only | models of its own except saved filters |

Dependency direction (allowed imports): `core` ← everyone. `localization` ← everyone except `core`.
`website` and `control` may call any app's `services`/`selectors`; no app imports `website` or `control`. `catalog` ← `ingestion`, `assets`, `tryon`,
`affiliate`, `engagement`, `partners`. `subscriptions` ← `tryon`, `billing`, `engagement`. Apps talk through
each other's `services.py` / `selectors.py` only, never through another app's models' internals or views.

## 6. Key design decisions (summary — details in ADRs)

| Decision | ADR |
|---|---|
| Modular monolith, Django 5.2 LTS + DRF | ADR-001 |
| Monorepo layout | ADR-002 |
| Server-rendered Django website (original design), one origin, cookie sessions | ADR-024, ADR-037, ADR-004 |
| Custom control console (Rizz), no Django admin | ADR-023 |
| Guest via signed HttpOnly cookie | ADR-005 |
| PostgreSQL + FTS, OpenSearch deferred | ADR-006 |
| Celery + Beat, queue topology, no cron | ADR-007 |
| Buckets + CDN + signed URLs | ADR-008 |
| Prefixed ULID public IDs | ADR-009 |
| API conventions | ADR-010 |
| Allowed-source ingestion with Scrapy | ADR-011 |
| Live AR in browser | ADR-012 |
| 3D Asset Factory with human approval | ADR-013 |
| Live dress try-on on the device (garment layer) | ADR-032 |
| Optional HD photo (dress VTON), provider-neutral | ADR-014 |
| GPU service boundary | ADR-015 |
| Versioned plans + atomic usage | ADR-016 |
| Provider-neutral billing, webhook inbox | ADR-017 |
| Color variants by material swap | ADR-018 |
| Global admin-managed languages/currencies, English/USD default | ADR-025 |
| Whole website translated (UI, catalog, pages, emails), language URL prefixes | ADR-026 |
| Products shown only in countries they ship to; brands always visible | ADR-027 |
| Observability stack | ADR-020 |
| Pilot category order (OPEN) | ADR-021 |

## 7. Alternatives considered

| Alternative | Why not chosen |
|---|---|
| Microservices from day 1 | Slower delivery, distributed transactions for quotas/billing; no measured need |
| FastAPI instead of Django | Loses auth ecosystem, ORM migrations, forms/templates for the control console |
| Next.js + TypeScript frontend | Rejected by founder (ADR-024/037): Django templates, one deployable and plain JS try-on modules remain the boundary |
| Stock Django admin | Rejected by founder (ADR-023): custom Rizz control console is the product admin |
| PKR/Pakistan-first, Urdu-ready | Rejected by founder (ADR-025): worldwide, admin-managed languages/currencies |
| Server-side live AR (stream frames) | Latency, GPU cost, severe privacy risk |
| Photo VTON as the main dress try-on | Not live, GPU cost per try, photo leaves the device (ADR-032); kept as optional HD photo |
| Image-to-3D auto publish | Wrong scale, broken thin parts/logos; trust and legal risk |
| OS cron + per-minute scraping | Blocks, legal risk, duplicate work; Beat gives schedules per source, locks, retries |
| JWT for web | Cookie sessions + CSRF are safer for browsers; tokens reserved for Flutter |
| OpenSearch now | Postgres FTS is enough for pilot catalog; add when measured |
| Hunyuan3D as primary 3D model | Licence excludes some territories; TRELLIS.2 (MIT) chosen, Hunyuan R&D only |

## 8. Cross-cutting concerns

Security & privacy → `09`. Performance, SLOs, capacity & cost → `10`. Deployment & observability → `11`.
Testing → `12`. Accessibility: WCAG 2.2 AA target for public web. i18n and currency: ADR-025.

## 9. Open items

- D-01 Pilot category order (ADR-021) — OPEN until Phase 0 gate.
- D-06 Payment provider and legal entity country (ADR-017 §Open) — OPEN until Phase 0 gate.
- Cloud provider/region (ADR in Phase 0: `ADR-022`) — OPEN.
- VTON provider winner (self-hosted FASHN vs commercial API) — decided by Phase 0 Spike B.
