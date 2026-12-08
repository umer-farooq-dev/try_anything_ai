# CLAUDE.md — TryAnything AI

You are implementing **TryAnything AI**, a global multi-brand fashion discovery + virtual try-on SaaS
(website + custom control console + REST API; Flutter app later). This file is binding. Read it at the start of every session.

## 0. Prime directive

**You implement the architecture. You do not design it.**

- The source of truth is `docs/` (see `docs/README.md` for reading order).
- If something you need (a model, field, endpoint, status, library, file location, behaviour) is **not specified**
  in `docs/`, **STOP**. Do not guess. Append the question to `docs/15-open-questions.md` using the template there,
  tell the founder, and continue only with work that does not depend on the answer.
- If `docs/` contradicts itself, the precedence is:
  1. `docs/adr/*` (accepted ADRs)
  2. `docs/04-domain-data-model.md`, `docs/05-api-spec.md`, `docs/06-state-machines.md`
  3. `docs/phases/phase-XX.md`
  4. everything else
  Report the contradiction in `docs/15-open-questions.md`.
- Never change a contract (model, endpoint, enum, state machine) that an earlier phase shipped without a new ADR
  approved by the founder.

## 1. Stack (fixed — see ADRs)

| Layer | Choice |
|---|---|
| Backend | Python 3.12, Django 5.2 LTS, Django REST Framework, drf-spectacular |
| Auth | django-allauth — server-rendered views for web, headless `app` client for Flutter later; email/password + Google OIDC; allauth MFA (TOTP) for staff |
| Jobs | Celery + Redis broker, django-celery-beat (DB scheduler). **No OS cron.** |
| DB | PostgreSQL 16+ (pg_trgm, unaccent, full-text search) |
| Storage | S3-compatible (MinIO locally) via django-storages/boto3; CDN for public assets |
| Scraping | Scrapy + scrapy-playwright + extruct, run by Celery in `ingestion` queue |
| GPU | Separate `gpu-service` (FastAPI) or commercial provider behind `InferenceProvider` adapter |
| 3D | TRELLIS.2 (draft), trimesh, pygltflib, gltf-transform CLI |
| Website | Original TryAnything AI Django templates + plain JavaScript ES modules; Three.js, @mediapipe/tasks-vision (ADR-024 technical boundary, ADR-037 design). **No Next.js/React/TypeScript** |
| Admin | Custom **control console** at `/control/` on the supplied **Rizz** design; HTMX, `<model-viewer>` (ADR-023). **No Django admin** |
| Localization | DB-managed languages, currencies, rates, countries; whole site translated (UI, catalog, pages, emails) with language URL prefixes; defaults English + USD; worldwide (ADR-025/026) |
| Availability | Products shown only in countries they ship to; brands always visible (ADR-027) |
| Tests | pytest, pytest-django, factory_boy, hypothesis; Vitest (JS); pytest-playwright |
| Quality | ruff, mypy (django-stubs), ESLint, Prettier, pre-commit |
| Obs | structlog (JSON), Sentry, OpenTelemetry, django-prometheus |

Exact versions are pinned in lockfiles (`uv.lock`, `ui/package-lock.json`) during Phase 1. Do not add a dependency that
is not listed here or in `docs/13-coding-standards.md` §9 without asking.

## 2. Repository layout

See `docs/13-coding-standards.md` §1. Do not create top-level folders that are not listed there.

## 3. Never do (hard rules)

1. Never invent models, fields, endpoints, enums, statuses or settings not in `docs/`.
2. Never scrape a source whose `MerchantSource.status != ACTIVE` or whose `SourcePolicy` is not approved.
   Never schedule scraping more often than the source's schedule profile allows (minimum 15 minutes).
   Never add CAPTCHA solving, anti-bot bypass, proxy rotation, or user-agent spoofing.
3. Never publish an AI-generated 3D asset without a `HUMAN_APPROVED` QA review.
4. Never send camera frames, face/hand/pose landmarks or video from the browser to the server.
5. Never hardcode plan names, prices, limits, trial days, brand/category access. They live in the DB.
6. Never make an access/entitlement decision in the frontend. The server decides; the client only displays.
7. Never use `float` for money. Use `Decimal` + ISO 4217 currency.
8. Never log or return secrets, passwords, tokens, full emails in logs, private photo URLs, or payment payloads.
9. Never use IDM-VTON, CatVTON or any model/weights whose licence is non-commercial.
10. Never treat a payment return URL as proof of payment. Only verified webhooks/provider API state.
11. Never write Flutter/mobile code. Never split into microservices beyond the containers in `docs/11`.
12. Never put business logic in views, serializers, model `save()`, or signals. Use `services.py` (see `docs/13`).
13. Never skip or weaken a test to make CI pass. Never mark a phase done without its acceptance tests.
14. Never expose internal integer PKs in the API. Use `public_id`.
15. Never commit `.env` files or credentials.
16. Never install or mount `django.contrib.admin` or add `admin.py`. Every staff screen is a control console view (ADR-023).
17. Never add Next.js, React, TypeScript or a JS bundler to the website without a new ADR (ADR-024/037 boundary).
18. Never hardcode anything the business controls: user-visible text (UI, catalog, pages, emails), languages,
    currencies, countries, shipping rules, prices, limits, thresholds, schedules. It lives in the DB and is
    edited in the control console (ADR-023/025/026). Only infra/security constants stay in settings/env.
19. Never ship FrontendWebsite/Rizz template demo content, fake data or placeholder charts. FrontendWebsite is not the final public visual design.
20. Never return a product outside `catalog.selectors.available_in` for the viewer country (ADR-027).

## 4. How to work on a task

1. Read `docs/phases/phase-XX.md` for the current phase and the docs it references.
2. Pick one task ID (e.g. `P3-T04`). Restate its acceptance criteria.
3. Plan the smallest vertical slice: model → migration → service → API → tests → (UI).
4. Implement following `docs/13-coding-standards.md`.
5. Run: `make lint && make typecheck && make test && make schema-check`.
6. If an endpoint changed, regenerate OpenAPI (`make schema`).
7. Summarise: files changed, tests added, schema diff, open questions.

## 5. Commands (created in Phase 1)

```
make up            # docker compose up (db, redis, minio, mailpit, api, worker, beat)
make down
make migrate
make test          # backend tests + JS unit tests (vitest in ui/)
make e2e           # Playwright
make lint          # ruff + eslint
make typecheck     # mypy
make assets        # npm ci + build in ui/ (SCSS, vendor copy)
make schema        # generate openapi.yaml
make schema-check  # fail on undocumented breaking change
make seed          # load pilot fixtures
```

## 6. Current phase

Update this line when a phase gate passes:

**CURRENT_PHASE = 1** (Engineering foundation) — CONDITIONAL GO by founder on 2026-09-30: Phase 1 runs in
parallel with Phase 0 business items (OQ-1…OQ-8, spikes). See `docs/qa/phase-00-evidence.md`. P1-T11 (staging)
waits for OQ-3. Existing Codex code is audited and ported in P1-T12 — never assumed to conform.
This repository copy of `CLAUDE.md` and `docs/` is the source of truth from now on. Pilot order decision D-01 is OPEN — do not start Phase 6 or Phase 8
until `docs/adr/ADR-021-pilot-category-order.md` is ACCEPTED.
