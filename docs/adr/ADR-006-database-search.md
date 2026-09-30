# ADR-006: PostgreSQL as system of record and search

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
Pilot catalog is small (hundreds–thousands of products).

## Decision
- PostgreSQL 16+, extensions `pg_trgm`, `unaccent`, `citext`.
- Product search: `SearchVectorField` (title A, brand B, category C, description D) + GIN index, trigram
  fallback for typos. Maintained by service on write, not by triggers.
- OpenSearch deferred until p95 search > 300 ms at real load or relevance goals fail.

## Consequences
+ One datastore. - Advanced ranking limited.

## Alternatives considered
OpenSearch/Meilisearch now (rejected: premature).
