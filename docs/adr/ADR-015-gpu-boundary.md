# ADR-015: GPU inference service boundary

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
GPU code has heavy dependencies and different scaling; must stay out of the Django image.

## Decision
- `gpu_service/`: FastAPI, endpoints `POST /v1/vton`, `POST /v1/image-to-3d`, `POST /v1/bg-remove`, `GET /healthz`.
- Auth: shared HMAC header `X-GPU-Signature` over body + timestamp (±300 s).
- Inputs are signed GET URLs; outputs are written to signed PUT URLs supplied in the request. No DB access.
- Synchronous per request with timeout (VTON 120 s, 3D 600 s); Celery dispatch task waits/polls.
- Responses include `model`, `model_version`, `checksum`, `gpu_seconds`.

## Consequences
+ Swappable providers, isolated deps.

## Alternatives considered
GPU inside Celery worker image (rejected: bloated, coupling).
