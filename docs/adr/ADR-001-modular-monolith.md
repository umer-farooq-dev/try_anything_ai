# ADR-001: Modular monolith on Django 5.2 LTS + DRF

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
Early product with one team, strong need for admin, auth, migrations and transactional consistency (quotas, billing).

## Decision
- One Django project `backend/` with apps listed in `01-system-design.md` §5.
- Django 5.2 LTS, Python 3.12, DRF, drf-spectacular.
- Apps communicate only via `services.py` (commands) and `selectors.py` (queries).
- GPU inference is the only separately deployed Python service (ADR-015).

## Consequences
+ Fast delivery, one DB transaction for quota+job creation. - Must enforce module boundaries by convention and import-linter (Phase 1).

## Alternatives considered
Microservices (rejected: no scale need), FastAPI (rejected: no admin/auth ecosystem).
