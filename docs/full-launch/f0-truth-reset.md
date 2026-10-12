# Full-launch F0: Truth Reset and Contract Freeze

- **Status:** IN PROGRESS
- **Track:** Full-launch program F0 (this does not replace the numbered Phase 00-13 records)
- **Owner:** Muhammad Ali Shah
- **Started:** 2026-10-12
- **Repository:** tryanything-ai, branch master

## Purpose

F0 reconciles the current repository, the numbered phase documents, the accepted ADRs and the Professional Real-Time Architecture v3.1. A capability is not called complete because a document says Done. It is complete only when code, automated test, manual visual evidence, staging evidence and production evidence are separately recorded.

## Current truth

1. The executable backend is backend/ and uses config.settings.*, Django 5.2, DRF, Celery, PostgreSQL and the custom Rizz console.
2. The repository also contains older root-level root/, src/ and manage.py settings that point at root.settings. This is a repository-boundary ambiguity and is not launch evidence.
3. django.contrib.admin is absent and /admin/ is intentionally unavailable. Staff administration is /control/ and follows ADR-023.
4. The current live clothing route is an ADR-032/P13 prototype. It is staff-only and uses a clean-image flood-fill cutout, pose landmarks and affine canvas placement. It does not yet have a reviewed GarmentLayer lifecycle, body-part segmentation, depth composer or professional occlusion.
5. The current website homepage control is a narrow homepage_config JSON setting with section toggles, one hero product and up to three banners. It is not the v3.1 page builder.
6. The current OpenAPI snapshot contains 50 /api/v1 paths. Site identity, navigation, page-layout, media-manifest, device, app-policy, push and sync contracts required by v3.1 are not yet present.
7. The backend test suite collected 626 tests (8 deselected). A full run was started on 2026-10-12 and timed out after 604 seconds without a trustworthy pass/fail result; this is UNVERIFIED, not PASS.
8. The working tree already had uncommitted live-dress changes before F0. F0 does not absorb them into a commit without a separate review.

## F0 completion rule

F0 is complete only when the founder has reviewed the capability ledger, accepted or rejected the proposed contract ADRs, and the repository can state its next executable task without ambiguity. F0 does not make a public launch and does not expose the current prototype to normal shoppers.

## Decisions frozen for implementation

- Custom Rizz console remains the only staff administration surface.
- The final public storefront is an original TryAnything AI design; FrontendWebsite/Pixio is not used as the final visual template.
- Rizz remains the custom control-console foundation only.
- All business content and presentation values are database-owned and console-published.
- Live camera frames, images and landmarks remain on the device.
- Product publication and Try-On publication remain separate states.
- A Try On button requires a published, reviewed, immutable asset bundle.
- Web and Flutter consume one versioned public content/API contract.
- No raw HTML, arbitrary JavaScript or unrestricted CSS is accepted by the page builder.

## Open approval

The proposed F0 ADRs in this folder are drafts. They must be accepted by the founder before schema or endpoint changes are treated as locked contracts.
