# ADR-003: Frontend: Next.js on the same parent domain

- **Status:** SUPERSEDED by [ADR-024](ADR-024-website-django-templates.md) — kept as history; do not implement
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
Catalog needs SEO (SSR); try-on needs a rich client; mobile comes later via the same API.

## Decision
- Next.js App Router, TypeScript strict, Tailwind, TanStack Query, next-intl.
- Domains: `www.<domain>` (web), `api.<domain>` (Django). Session and CSRF cookies set on `.<domain>` with
  `SameSite=Lax`, `Secure`, `HttpOnly` (session). CORS allowlist = web origin, credentials allowed.
- Server components fetch public catalog from API with ISR/revalidate; authenticated data fetched client-side.
- API types generated from OpenAPI (`openapi-typescript`) — never hand-written.

## Consequences
+ SEO + rich client. - Two deployables, cookie domain config must be exact.

## Alternatives considered
Django templates (rejected: weak for try-on), separate domains without shared parent (rejected: third-party cookie issues).
