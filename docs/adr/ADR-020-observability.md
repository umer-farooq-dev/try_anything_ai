# ADR-020: Observability stack

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
Need traceability from day one.

## Decision
- structlog JSON logs with `trace_id`, `request_id`, `subject_type`, never PII.
- Sentry (backend + frontend), OpenTelemetry traces (Django, Celery, requests), django-prometheus metrics.
- Health: `/api/v1/health/live`, `/api/v1/health/ready` (DB, Redis, storage).

## Consequences
+ Debuggable.

## Alternatives considered
Print logging (rejected).
