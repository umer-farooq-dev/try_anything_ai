# Phase 1 engineering foundation

Status: local implementation and automated checks complete; full exit verification pending.

Phase 0 revised technical gate: GO under phase-0/revision-2.md. Business/legal
launch decisions are deferred by the owner and are not technical blockers.

## Implemented

- Supplied Rizz custom admin shell at /control/ and original Pixio design system
  at /. The storefront keeps Pixio's responsive header, hero, spacing, motion,
  typography and supplied assets while all demo commerce/blog content is removed.
  Its content and working links now reflect only implemented TryAnything AI phases.
  Stock Django admin URL removed; custom dashboard requires active staff plus
  configuration view permission. English/USD are seeded idempotently.
- Language, currency, translation and singleton default models with constraints.
  Read-only bootstrap API, version metadata and committed OpenAPI baseline.
  Full editors, MFA and role-management screens remain Phase 2.
- Generic API problem errors including Django 404/500, trace IDs, safe request
  metadata logs, permission tests, baseline role seeds and default-off flags.
- Application-layer append-only audit foundation. It is not DB/WORM immutability.
- PostgreSQL/Redis/S3 readiness, private signed storage configuration and real
  Celery/cache/storage round-trip command. Eager workers cannot fake success.
- Locked Docker build, non-root runtime, local Compose S3 emulator, production
  static manifest collection, schema-drift CI and PostgreSQL integration job.
- Disposable migration rollback/reapply script and deployment/rollback runbook.

## Verified locally on 2026-09-16

43 pytest tests plus 40 static-asset subtests passed, including permissions,
defaults, storefront identity/auth-state rendering, error envelopes,
dependency failures, signed S3 mock round trips, flags and ORM audit guards.
Ruff and Bandit passed; migrations are consistent; OpenAPI validation passed.
Dependency audit reported no known vulnerabilities (local project is not a
PyPI package and is skipped). Theme CSS compiled with vendor deprecation warnings.
Strict static collection passed: 585 source files, 1119 post-processing outputs.
SQLite configuration rollback/reapply and idempotent reseeding passed on a fresh
temporary database. Local migration 0003 applied and baseline roles seeded.
DEBUG=False HTTP smoke on port 8017 passed for homepage, bootstrap, readiness,
metadata, both theme stylesheets and the homepage's hashed CSS references.

Local service check: database/cache/filesystem OK; broker explicitly disabled.
This does not verify PostgreSQL, Redis, remote storage or a running Celery worker.

## Outstanding full exit evidence

- Real Docker/PostgreSQL/Redis/Celery/S3 stack run: Docker and service executables
  unavailable here. The committed CI checks have NOT run remotely.
- Browser visual/responsive review: browser integration unavailable; Django
  rendering/HTTP checks are not a substitute for visual acceptance.
- Staging TLS deployment and production-style backup restore/rollback: no
  deployment target configured. Disposable SQLite rehearsal is not this proof.

Do not label Phase 1 production-ready or its full deployment gate passed until
these checks have evidence. No push or external deployment was performed.

See [operations and rollback](phase-1-operations.md) and README for setup.
Port 8000 is used by another project; this project uses 8017 for local checks.
This machine inherits DEBUG=release: set DEBUG=True only for development;
production and container static smoke tests keep DEBUG=False.
