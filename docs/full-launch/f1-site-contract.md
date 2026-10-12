# F1/UI1 — Site and mobile contract vertical slice

Status: IMPLEMENTED IN CODE, database-backed integration test pending a healthy PostgreSQL/Redis test environment.

F1 establishes the first shared contract consumed by the original Django storefront now and Flutter later. It does
not add Flutter source code and it does not publish hardcoded demo content.

## Delivered

- `SiteIdentity` singleton for site name, tagline, logo, favicon, theme key and content version.
- Versioned `NavigationMenu` rows with a published-only read path.
- Versioned `PageLayout` rows with published sections controlled by staff.
- Public APIs:
  - `GET /api/v1/site/config`
  - `GET /api/v1/site/navigation?location=header`
  - `GET /api/v1/site/pages/{slug}/layout`
- Additive OpenAPI annotations and ETag/content-version response headers.
- Contract tests for identity, latest published navigation, page-layout publication and missing layouts.
- Existing Rizz control-console extensions for identity, navigation and page-layout draft/publish workflows.

## Gate before F1 close

1. Run the focused tests against the controlled PostgreSQL/Redis environment.
2. Generate and review the OpenAPI diff.
3. Wire the public storefront shell to these APIs without embedding brand, menu, logo or section values in templates.

The existing product/try-on prototype remains outside this F1 commit and will be evaluated under the preparation and
runtime phases after the shared contract is stable.
