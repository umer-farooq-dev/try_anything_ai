# ADR-010: API conventions

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
Consistent contract for web and future Flutter.

## Decision
See `05-api-spec.md` §1 (versioning, errors, pagination, idempotency, caching, auth). drf-spectacular generates `openapi.yaml`; CI diff blocks undocumented breaking changes.

## Consequences
+ Predictable clients.

## Alternatives considered
Ad-hoc per-endpoint styles (rejected).
