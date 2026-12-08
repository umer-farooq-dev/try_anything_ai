# ADR-037: Original TryAnything AI storefront design

- **Status:** ACCEPTED (supersedes ADR-024 for public visual design)
- **Date:** 2026-10-12
- **Deciders:** Founder (Muhammad Ali Shah)
- **Supersedes:** ADR-024's supplied Pixio storefront-design decision; ADR-024's Django/server-rendered, one-origin and plain-JavaScript technical constraints remain in force unless explicitly changed.

## Context

The supplied FrontendWebsite/Pixio folder was useful as an initial reference and an earlier shell was
integrated from it. The founder has now decided that the public TryAnything AI website must be original,
premium and purpose-built for multi-brand live try-on. The Rizz template remains the custom staff console
only. The final public website must not ship the FrontendWebsite demo/template visual design.

Current and emerging try-on products such as Google Shopping, Snap, Perfect Corp, Walmart and Meta show
useful general patterns: clear product discovery, a visible Try On action, camera-first controls, category
specific guidance, shoppable video and a strong product-to-purchase journey. These patterns may be researched
and translated into an original TryAnything AI design; no competitor branding, layout, artwork, wording or
trade dress is copied.

## Decision

- Build a custom original TryAnything AI storefront with Django templates and plain JavaScript ES modules.
- Keep the existing technical constraints from ADR-024: server rendering, one origin, cookie/CSRF web auth,
  API reuse, SEO, localization, accessibility and no React/Next.js/TypeScript unless a future ADR permits it.
- Do not use FrontendWebsite as the final public visual template. Its assets may be inspected as historical
  reference only; new public components, styles, imagery and compositions are authored for TryAnything AI.
- Keep Rizz (`AdminDashboard/`) as the only staff console visual foundation under `/control/`.
- The storefront direction is Editorial Tech Luxe: premium multi-brand discovery, category cards, live-demo
  hero, Try-On Stories/video, product rails, privacy proof and a focused dark live camera studio.
- Every public visual/business value remains admin-controlled through the site-content contract proposed in
  ADR-033: identity, logo, favicon, theme tokens, navigation, page sections, videos, text, SEO and links.
- The page builder uses safe schema-validated components; it is not a raw HTML/CSS/JavaScript editor.

## Consequences

The website needs a new design system, responsive wireframes, component registry, visual regression suite and
new Rizz content controls. Existing Pixio-derived templates can be migrated selectively for behavior and
accessibility, but they are not treated as the final visual design. Existing user-facing business values must
be moved from templates/static fallbacks into published database content.

## Alternatives considered

- Supplied Pixio as the final website: rejected by founder; it does not express the desired original try-on
  product and is too close to a generic fashion demo.
- Copy Meta/Google/Snap: rejected; only general UX lessons are transferable, not trade dress or assets.
- React/Next.js rebuild: rejected for now; Django templates and plain ES modules remain the fixed technical
  boundary from ADR-024.
