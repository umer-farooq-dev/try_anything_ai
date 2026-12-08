# ADR-033: Versioned admin-controlled site content

- **Status:** PROPOSED (F0; founder approval required)
- **Date:** 2026-10-12
- **Deciders:** Founder review pending

## Context

ADR-023 already requires that business-controlled values live in the Rizz console, but the current
homepage is a narrow JSON setting and several storefront presentation values still live in templates.
The professional website and future Flutter client need one published, versioned content contract.

## Proposal

Add SiteIdentity, ThemeVersion, NavigationMenu/MenuItem, PageLayout/PageLayoutVersion, PageSection,
MediaAsset/VideoAsset, SEOProfile and AnnouncementBar records. The page builder accepts only approved,
schema-validated components. Publish is Draft -> Preview -> Approval -> Scheduled/Published -> Archived;
published versions are immutable and rollback changes an active pointer. Templates contain structure,
not business copy, URLs, media or theme values.

Add site config, navigation, page layout and media manifest endpoints for web and Flutter. Publish emits
cache invalidation and every change is audited.

## Consequences

The Rizz console can control the website without code deployments. Arbitrary HTML/JS/CSS is excluded for
security and renderer compatibility. This requires new migrations, control screens and OpenAPI schemas.
