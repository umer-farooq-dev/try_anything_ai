# ADR-035: Shared site and mobile system API contract

- **Status:** PROPOSED (F0; founder approval required)
- **Date:** 2026-10-12
- **Deciders:** Founder review pending

## Context

The current OpenAPI has catalog, account, billing and try-on routes but not the public site-content,
device, app-policy, push, sync, deep-link and runtime-manifest groups required by the architecture.
Flutter will be built later and must not receive a second business contract.

## Proposal

Add site/config, site/navigation, site/pages/{slug}/layout, site/media/{id}/manifest, system/app-config,
system/app-policy, system/capabilities, system/asset-manifest, devices, push-token, sync/changes and
deep-links/resolve endpoints. Use public IDs, additive /api/v1 changes, OpenAPI generation, ETags/content
versions and cache invalidation. F0 adds no Flutter source code.

## Consequences

Web and Flutter render the same published identity, theme, sections, media and localization semantics.
Client compatibility becomes a publication gate and endpoint/schema tests become mandatory.
