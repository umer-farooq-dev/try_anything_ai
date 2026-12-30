# Architecture Decision Records

Format: Context / Decision / Consequences / Alternatives. New ADRs use the next number. An ADR is changed only by a new ADR that supersedes it.

| ADR | Title | Status |
|---|---|---|
| [ADR-001](ADR-001-modular-monolith.md) | Modular monolith on Django 5.2 LTS + DRF | ACCEPTED |
| [ADR-002](ADR-002-monorepo-layout.md) | Monorepo layout | ACCEPTED (amended by ADR-024) |
| [ADR-003](ADR-003-frontend-nextjs.md) | Frontend: Next.js on the same parent domain | SUPERSEDED by ADR-024 |
| [ADR-004](ADR-004-auth.md) | Authentication: django-allauth, cookie sessions, staff MFA | ACCEPTED (amended by ADR-024) |
| [ADR-005](ADR-005-guest-sessions.md) | Guest sessions via signed HttpOnly cookie | ACCEPTED |
| [ADR-006](ADR-006-database-search.md) | PostgreSQL as system of record and search | ACCEPTED |
| [ADR-007](ADR-007-jobs-queues.md) | Celery + Redis + Beat; queue topology; no cron | ACCEPTED |
| [ADR-008](ADR-008-storage.md) | Object storage buckets, CDN and signed URLs | ACCEPTED |
| [ADR-009](ADR-009-public-ids.md) | Prefixed ULID public identifiers | ACCEPTED |
| [ADR-010](ADR-010-api-conventions.md) | API conventions | ACCEPTED |
| [ADR-011](ADR-011-ingestion.md) | Allowed-source ingestion with Scrapy; polite schedules | ACCEPTED |
| [ADR-012](ADR-012-live-ar.md) | Live AR runs entirely in the browser | ACCEPTED |
| [ADR-013](ADR-013-asset-factory.md) | AI 3D Asset Factory with mandatory human approval | ACCEPTED |
| [ADR-014](ADR-014-dress-vton.md) | Dress try-on: front-view photo VTON, provider-neutral | SUPERSEDED as main flow by ADR-032 (kept as optional HD photo) |
| [ADR-015](ADR-015-gpu-boundary.md) | GPU inference service boundary | ACCEPTED |
| [ADR-016](ADR-016-plans-entitlements.md) | Versioned plans, server-side entitlements, atomic usage | ACCEPTED |
| [ADR-017](ADR-017-billing.md) | Provider-neutral billing and webhook inbox | ACCEPTED (provider OPEN: D-06) |
| [ADR-018](ADR-018-color-variants.md) | Color variants via material swap | ACCEPTED |
| [ADR-019](ADR-019-localization.md) | English UI, RTL-ready, PKR default | SUPERSEDED by ADR-025 |
| [ADR-020](ADR-020-observability.md) | Observability stack | ACCEPTED |
| [ADR-021](ADR-021-pilot-category-order.md) | Pilot category order (D-01) | PROPOSED — OPEN |
| ADR-022 | Cloud provider & region | To be written at Phase 0 gate |
| [ADR-023](ADR-023-custom-control-console.md) | Custom control console (Rizz) replaces Django admin | ACCEPTED |
| [ADR-024](ADR-024-website-django-templates.md) | Website: server-rendered Django templates; visual design superseded by ADR-037 | ACCEPTED (technical) |
| [ADR-025](ADR-025-global-localization.md) | Global, admin-managed languages and currencies (English/USD default) | ACCEPTED |
| [ADR-026](ADR-026-content-translation.md) | The whole website is translated — UI, catalog and content | ACCEPTED (MT provider chosen in the console: OQ-11) |
| [ADR-027](ADR-027-country-availability.md) | Country availability — products are shown only where they ship | ACCEPTED |
| [ADR-028](ADR-028-catalog-governance.md) | Catalog governance — last-good rollback, duplicate merge, catalog alerts | ACCEPTED |
| [ADR-029](ADR-029-error-codes-framework.md) | Error codes for framework-level failures | ACCEPTED |
| [ADR-030](ADR-030-local-object-storage.md) | Local and CI object storage: moto server instead of MinIO | ACCEPTED |
| [ADR-031](ADR-031-console-managed-integrations.md) | Business integrations configured in the control console, encrypted at rest | ACCEPTED |
| [ADR-032](ADR-032-live-garment-tryon.md) | Clothes are tried on live, on the device, like every other product | ACCEPTED |
| [ADR-033](ADR-033-site-content-contract.md) | Versioned admin-controlled site content | PROPOSED (F0) |
| [ADR-034](ADR-034-tryon-preparation-and-garment-lifecycle.md) | Governed TryOnPreparation and GarmentLayer lifecycle | PROPOSED (F0) |
| [ADR-035](ADR-035-site-and-mobile-system-contract.md) | Shared site and mobile system API contract | PROPOSED (F0) |
| [ADR-036](ADR-036-full-launch-evidence-gate.md) | Evidence-based full-launch gate | PROPOSED (F0) |
| [ADR-037](ADR-037-original-storefront-design.md) | Original TryAnything AI storefront design | ACCEPTED; supersedes ADR-024 visual design |
| [ADR-038](ADR-038-live-3d-garment-engine.md) | Live 3D garment engine: rigged templates on the device; 2D engine stays as fallback | ACCEPTED |
| [ADR-039](ADR-039-hosted-photo-tryon-providers.md) | Hosted photo try-on providers (OpenAI, FLUX VTO, FASHN) as optional console choices | ACCEPTED |
| [ADR-040](ADR-040-photo-tryon-readiness.md) | Photo try-on readiness: front or front+back pictures, price-per-picture cap, outside-service consent, licence check, staff test mode | ACCEPTED |
| [ADR-041](ADR-041-home-page-showcase.md) | Home page showcase: hero video or collage, how-it-works videos, big brand cards, best products per brand | ACCEPTED |
