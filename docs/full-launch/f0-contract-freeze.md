# Full-launch F0 Contract Freeze

These are implementation contracts proposed for founder approval. They are intentionally separate from the current accepted ADRs until the founder accepts them.

## Content contract

The public site reads one published content version containing:

- SiteIdentity: site/app name, legal name, logos, favicon, app icons, social image and theme color.
- ThemeVersion: safe colors, typography, spacing, radius, button/card and image tokens.
- NavigationMenu and MenuItem: header, mega-menu, mobile and footer locations.
- PageLayout, PageLayoutVersion and PageSection: ordered, localized, schema-validated components.
- MediaAsset and VideoAsset: immutable renditions, poster, captions, rights, expiry, focal point and tags.
- SEOProfile and AnnouncementBar.

The page builder supports approved component types only: HERO_VIDEO, BRAND_RAIL, CATEGORY_GRID, LIVE_DEMO, HOW_IT_WORKS, TRYON_STORIES, PRODUCT_RAIL, EDITORIAL_BANNER, CURATED_LOOKS, TRUST_PRIVACY, APP_PROMO, TESTIMONIALS, FAQ and NEWSLETTER.

Publication is Draft -> Preview -> Approval -> Scheduled/Published -> Archived. Published versions are immutable; rollback changes a pointer. Install seeds create editable drafts and never overwrite staff edits. Public templates contain structure, not business copy, URLs, media or theme values.

## API contract additions

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /api/v1/site/config | Published identity, theme, defaults and content version |
| GET | /api/v1/site/navigation?location= | Published menu for a location |
| GET | /api/v1/site/pages/{slug}/layout | Ordered page sections for web and Flutter |
| GET | /api/v1/site/media/{id}/manifest | Responsive media/video renditions, captions and tags |
| GET | /api/v1/system/app-config | Public maintenance/support/policy settings |
| GET | /api/v1/system/app-policy?platform=&version= | Mobile compatibility and forced-update policy |
| GET | /api/v1/system/capabilities | Plugin and device requirements |
| GET | /api/v1/system/asset-manifest | Runtime/model bundles and checksums |
| POST | /api/v1/devices | Register a web/mobile installation capability |
| PATCH | /api/v1/devices/{id} | Update app version and capability |
| PUT/DELETE | /api/v1/devices/{id}/push-token | Rotate/revoke push token |
| GET | /api/v1/sync/changes?cursor= | Incremental mobile sync |
| POST | /api/v1/deep-links/resolve | Resolve safe public destinations |

All responses use public IDs, version headers/ETags, cache invalidation on publish and generated OpenAPI schemas. Flutter consumes the same contract later; F0 does not add Flutter source code.

## Try-on preparation contract

The product can be catalog-published before Try-On is ready, but it cannot display a Try On action until TryOnPreparation reaches an approved, published state. Preparation selects the approved category plugin, asset mode, rights evidence, calibration, occlusion profile and immutable bundle. Every failed or blocked preparation has an explainable blocker code and retry history.

## Acceptance

F0 contract freeze is accepted when:

1. Founder approves the proposed ADRs.
2. Models, endpoint names, state transitions and component schemas are added to the canonical docs.
3. Existing accepted contracts are not silently changed.
4. The OpenAPI diff and migration plan are reviewed before implementation.
