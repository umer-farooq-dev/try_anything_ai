# ADR-007: Celery + Redis + Beat; queue topology; no cron

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
Scheduled ingestion, asset pipeline, GPU jobs, emails, webhooks processing need retries and isolation.

## Decision
Queues: `default`, `notifications`, `billing`, `analytics`, `ingestion`, `assets`, `gpu-vton`, `gpu-3d`.
- django-celery-beat DatabaseScheduler; schedules created per `MerchantSource` from its schedule profile.
- Every task is **idempotent**, has `acks_late=True`, explicit `max_retries`, exponential backoff with jitter.
- Distributed locks via Redis (`core.locks.lock(key, ttl)`) for per-source sync and per-job claims.
- Task payloads carry IDs only (public_id), never full objects or PII.

## Consequences
+ Isolation per workload. - Must monitor queue depth per queue.

## Alternatives considered
OS cron (rejected), RQ (rejected: fewer features).
