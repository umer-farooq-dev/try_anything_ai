# 12 — Testing Strategy

## 1. Pyramid & tools
| Layer | Tool | Location | Required for |
|---|---|---|---|
| Unit (services, pure logic) | pytest, hypothesis | `backend/apps/<app>/tests/test_services_*.py` | every service function |
| Model/DB constraints | pytest-django | `tests/test_models.py` | every unique/check constraint |
| API | DRF APIClient | `tests/test_api_*.py` | every endpoint: happy, validation, auth, ownership (404), throttling where set |
| Contract | drf-spectacular validate + schemathesis (staging, nightly) | CI | schema |
| Concurrency | pytest with `transaction=True` + threads | `tests/test_concurrency_*.py` | usage reserve, webhook dedupe, merge |
| State machines | parametrized tests of allowed/forbidden transitions | `tests/test_state.py` | every machine in `06` |
| Spiders/adapters | saved fixtures (HTML/JSON) in `ingestion/tests/fixtures/<source>/` | offline | every spider |
| Celery tasks | `CELERY_TASK_ALWAYS_EAGER` in tests + idempotency re-run | | every task |
| Template/view | pytest-django client | `backend/apps/website|control/tests/` | every page: renders, permissions, escaping, language/currency variants |
| JS unit | Vitest | `ui/tests/` (imports `backend/static/storefront/js/`) | try-on plugin math, smoothing, guidance rules, money/format helpers |
| E2E | Playwright (pytest-playwright, Django live server) | `backend/e2e/` | journeys listed per phase |
| AR quality | manual device rubric + recorded metrics | `docs/qa/` evidence | Phase 7, 9 |
| VTON quality | golden set scoring sheet | `docs/qa/` | Phase 0, 8 |
| Load | k6 scripts `infra/k6/` | staging | Phase 4, 12 |
| Security | pip-audit, npm audit, gitleaks, Trivy, ZAP baseline | CI / Phase 12 | |

## 2. Rules
- Factories (factory_boy) for every model in `<app>/tests/factories.py`; no fixtures JSON for domain data.
- External services are always faked in tests: `billing` → `FakeProvider`; inference → `FakeInferenceProvider`
  returning fixture files; storage → moto or MinIO in CI; email → locmem.
- Every bug fix adds a regression test.
- Coverage gate: services ≥ 90%, overall backend ≥ 80%, try-on JS math/guidance ≥ 90%.
- Tests must not depend on network or wall-clock (use `freezegun`/`time-machine`).
- Acceptance criteria in phase files are written as **Given/When/Then**; each maps to ≥ 1 automated test named
  `test_<taskid>_<short>` (e.g. `test_P5_T03_concurrent_reserve_never_overspends`).

## 3. Mandatory negative tests (all phases)
Cross-subject access → 404; guest calling user-only endpoint → 401; staff role outside matrix → 403;
idempotency key reuse with different body → 409; invalid state transition → 400; PII absent from logs
(log capture assertion).

## 4. Release evidence pack (per phase gate)
Commit SHA, migrations list, OpenAPI checksum + diff, test report, coverage, E2E video/screens, device matrix
(AR phases), known issues, security scan summary, decision GO / CONDITIONAL GO / NO-GO signed by founder.
Store in `docs/qa/phase-XX-evidence.md`.
