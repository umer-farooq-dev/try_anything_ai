# Phase 1 — Engineering foundation & API contract

| Field | Value |
|---|---|
| Release | R0 |
| Effort | 2 weeks |
| Depends on | Phase 0 (OQ-3 for staging) |
| Docs to read | 02, 04 §13, 05 §1, 08, 11, 12, 13, ADR-001/002/007/008/009/010/020/023/024/025/026/027 |

## Goal
A deployable, observable, repeatable monorepo that every later phase builds on.

## Out of scope
- Any domain model beyond `core` and `localization`. - Website/console pages beyond the shells, status and localization screens.

## Tasks
| ID | Task |
|---|---|
| P1-T01 | Monorepo skeleton per `13` §1; Makefile targets from CLAUDE.md §5 |
| P1-T02 | Django project `config/settings/*`, django-environ, `.env.example` |
| P1-T03 | `core`: BaseModel, PublicIdMixin (ULID), AuditEvent, IdempotencyRecord, `core.state.StateMachine`, `core.locks`, `core.subjects` (stub), exception handler + error codes, cursor pagination class, request-id middleware |
| P1-T04 | Celery app with all queues (ADR-007), beat with DatabaseScheduler, example idempotent task |
| P1-T05 | Storage: buckets per ADR-008, `core.storage.signed_get/put` helpers, MinIO init |
| P1-T06 | structlog JSON + redaction processor, Sentry, OTel, django-prometheus, `/health/live`, `/health/ready`, `/meta` |
| P1-T07 | drf-spectacular; `make schema`, `make schema-check` (diff vs main) |
| P1-T08 | Website shell (Pixio `base.html`, header/footer, language/currency switchers, error pages) and control shell (Rizz `base.html`, sidebar, topbar, login routing) per `08` §2; `ui/` build (SCSS, vendor copy); `api.js`, `i18n.js`, `money.js`; demo content removed; `/admin/` 404 |
| P1-T09 | Docker Compose (`11` §3) incl. mailpit and gpu-mock |
| P1-T10 | CI workflows (`11` §5); import-linter contracts for app boundaries |
| P1-T11 | Staging deploy + rollback rehearsal |
| P1-T12 | Audit existing Codex code: list keep/rewrite/delete in `docs/qa/phase-01/codex-audit.md`; port only what matches |
| P1-T13 | `localization` app (`04` §13): models, services, selectors, `{% t %}`/`{% money %}` tags, request resolution of language/currency/country (`05` §1.2, ADR-027 geo header), seed `en`/`USD` and the ISO country list idempotently, `GET /bootstrap` |
| P1-T14 | Control: dashboard (live counts only), system status (fresh dependency probes), audit log (paginated, permission-gated) |

## Acceptance criteria (Given / When / Then → automated test per line unless marked MANUAL)
- Given a clean clone, when `make up && make migrate && make test`, then all pass with no manual steps.
- Given a request without `X-Request-ID`, then response has one and logs contain the same `request_id`.
- Given an unhandled domain exception, then response matches error envelope with `trace_id`.
- Given `make schema-check` with a removed field, then CI fails.
- Given a model with PublicIdMixin, then `public_id` matches `^[a-z]{3}_[0-9A-HJKMNP-TV-Z]{26}$`.
- Given a log call with `password=` or `email=`, then output contains redacted/hashed value.
- Given `/health/ready` with Redis down, then 503.
- Given `GET /admin/`, then 404; `django.contrib.admin` not in `INSTALLED_APPS`.
- Given seeds run twice, then exactly one `en` language, one `USD` currency, one row per ISO country and one LocalizationSettings row.
- Given geo header `FR` and no user/cookie choice, then viewer country is FR and, if FR has a default currency, that currency is the display currency.
- Given a key with no published translation for the active language, then the English source is rendered.
- Given `ta_lang=fr` where `fr` is disabled, then the default language is used.
- Given the home page, then `<html lang dir>` matches the active language.
- MANUAL: staging reachable over TLS; rollback to previous image rehearsed.

## Exit gate
CI green, staging live, OpenAPI artifact published, trace visible end-to-end, codex audit done, CLAUDE.md CURRENT_PHASE=2.
