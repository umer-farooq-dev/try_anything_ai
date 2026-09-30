# P1-T12 — Codex code audit

| Field | Value |
|---|---|
| Date | 2026-09-30 |
| Audited | `master` @ `425826d` (22 commits by Codex, 15–17 Sep 2026) |
| Not audited | Uncommitted Codex WIP, saved unchanged on branch `codex/wip-catalog-editor` (broken: `forms.py` import) |
| Baseline | `master` passes 83 pytest tests + 57 subtests locally (SQLite) |
| Measured against | `CLAUDE.md`, docs `01`–`15`, ADR-001…027 |

Verdicts: **KEEP** = port as is (path/names may move). **REWRITE** = the idea is right but the contract (model,
field, enum, endpoint, layering) differs from the docs, so rebuild it to spec and reuse the logic and tests where
they fit. **DELETE** = boilerplate or out of scope, with no place in the architecture.

## 1. Summary

The Codex code is a working foundation. Its direction is close to the architecture: custom Rizz admin, Pixio
site, DB languages/currencies, allauth + MFA, request IDs, health probes, CI. Its **contracts** do not match
the binding docs, though. It has no `public_id`, no `BaseModel`, a different error envelope, lowercase enums,
different catalog/ingestion models, business logic in views, and an unused `django.contrib.admin`. It also
carries a large inherited boilerplate ("Exarth" starter: Application, management/Country/State, dashboard,
whisper, generic CRUD mixins, crispy forms). Its templates contain hardcoded English text, and none of them
use the translation catalogue.

**Recommendation:** build the Phase 1 layout fresh (`backend/`, `ui/`, `infra/`) and port only the KEEP items
and the reusable parts of the REWRITE items into it. Start **fresh migrations** (`0001_initial` per app). No
production data exists, and migrating 16 legacy migrations to the new contracts would cost more than it saves.
The local `db.sqlite3` is discarded; seeds rebuild it.

Rough share of the existing code that survives: about 25% as is, 35% reused inside rewrites, 40% deleted.

## 2. Project level

| Item | Verdict | Notes → target |
|---|---|---|
| Layout `root/`, `src/`, `src/services/*`, `src/apps/*` | REWRITE | → `backend/config/`, `backend/apps/<app>/` (`13` §1) |
| `root/settings/{base,local,test,production,container,build,integration}.py` | REWRITE | → `config/settings/{base,local,test,staging,production}.py`. Keep django-environ use, S3 options, allauth rate limits, cache/DB timeouts, production hardening. Remove `django.contrib.admin`, crispy, widget_tweaks, phonenumber, django_resized, dj_rest_auth, authtoken, django_filters. `TIME_ZONE` = UTC (it is Asia/Karachi now) |
| `root/urls.py` | REWRITE | Drop `/whisper/`, `/dashboard/`, `/management/`, `accounts/` staff CRUD, `/_allauth/browser`. Add `i18n_patterns` for website pages (ADR-025/026) |
| `root/celery.py` | REWRITE | Keep; add the queue topology of ADR-007, beat DatabaseScheduler, task defaults |
| `root/model_lookup.py` | DELETE | Serves the boilerplate CRUD only |
| `pyproject.toml`, `uv.lock` | REWRITE | Move into `backend/`. Keep Django 5.2, DRF, drf-spectacular, allauth[mfa,socialaccount], environ, storages[s3], psycopg, celery, redis, whitenoise, gunicorn, Pillow, cors-headers. Add from `13` §9: structlog, django-waffle, django-celery-beat, argon2-cffi, pydantic, python-ulid, import-linter, markdown-it-py, factory-boy, hypothesis, time-machine, mypy/django-stubs. Remove the DELETE packages above. `requirements.txt` → DELETE (uv only) |
| `Dockerfile` | KEEP (move to `infra/docker/`) | Good: uv locked sync, non-root user, collectstatic at build. Add the `ui/` build stage |
| `compose.yaml` | REWRITE | Keep db/redis/web/worker/tests shape. Replace the moto `storage` with MinIO + minio-init. Add mailpit, beat, per-queue worker commands (`11` §3) |
| `.github/workflows/foundation.yml` | REWRITE | Keep: uv sync, ruff, makemigrations --check, pytest, spectacular --validate + schema diff, bandit, pip-audit, npm build, collectstatic, compose smoke. Add mypy, import-linter, vitest, gitleaks, Trivy, path filters (`11` §5) |
| `scripts/rehearse_migrations.py` | KEEP (→ `infra/scripts/`) | Useful rollback rehearsal |
| `Makefile` | NEW | Targets from `CLAUDE.md` §5 |
| `.env.example` | REWRITE | Variables from `11` §4 only |
| `db.sqlite3`, `media/`, `assets/`, `.cache/`, `tmp/` (untracked) | DELETE locally | Generated. Make sure all stay git-ignored |
| `prototypes/phase0-ar/` | KEEP (→ `spikes/glasses-ar/`) | Basis for Spike C (P0-T06). Throwaway, never imported |
| `docs/openapi.yaml` | REWRITE | Regenerate after the new contracts. The current schema is Codex's |

## 3. `core`

| Item | Verdict | Notes |
|---|---|---|
| `middleware.RequestIDMiddleware` | KEEP + extend | ID validation, echo header, `X-API-Version` and timing are right. Move the logging to structlog; the error rewrite goes to the new envelope |
| `logging.JsonFormatter` | REWRITE | → structlog with the redaction processor (`09` §2, ADR-020) |
| `health.py` probes | KEEP | Good bounded probes. `/health/ready` must return 503 when Redis/DB/storage fail (the acceptance test in P1) |
| `storage.ThemeStaticStorage` | KEEP | Needed for the vendor map files of Pixio/Rizz |
| `tasks.health_roundtrip` + `check_services` command | KEEP | Deployment smoke |
| `handlers.handler404/500` | KEEP | Templates to be restyled + translated |
| `models.Application` (Exarth: hardcoded phones, Abbottabad address, exarth.com) | DELETE | Violates the no-hardcode rule. Site identity lives in `SiteSetting`/`ContentPage` |
| `models.*_validator` (US zip, `(xxx) xxx-xxxx` phone, domain) | DELETE | US/boilerplate specific |
| `context_processors.application` | DELETE | Replaced by the localization/site context |
| `mixins.py`, `bll.py`, `managers.py`, `views.AjaxCRUDView`, `forms.get_dynamic_crispy_form`, `templatetags/core_tags.py`, `core2_tags.py`, `admin.py`, `helpers.py`, empty `signals/validators.py` | DELETE | Generic CRUD scaffolding for the boilerplate admin. It bypasses services (ORM writes in views) and has hardcoded English. Control screens are built per `08` §7 |
| Missing: `BaseModel`, `PublicIdMixin` (ULID), `IdempotencyRecord`, `core.state.StateMachine`, `core.locks`, `core.subjects`, `core.exceptions`, error-code registry | NEW | P1-T03 |

## 4. `api`

| Item | Verdict | Notes |
|---|---|---|
| `errors.py` (`application/problem+json`, lowercase codes) | REWRITE | → `{"error": {code, message, fields, retryable, trace_id, details}}` with the uppercase code registry (`05` §1.3). Keep the "never leak 5xx internals" behaviour and the Django 404/500 → envelope conversion |
| `pagination.DefaultCursorPagination` | REWRITE | → `?cursor=&limit=` (max 60), response `{results, next_cursor, has_more}` |
| Views `Liveness`, `Readiness`, `Meta` | KEEP (reshape) | `/meta` payload per `05` §2.1 |
| `configuration.views.BootstrapView` | REWRITE | Payload per `05` §2.1 (languages, currencies, countries, viewer) |
| Account views: consents, export, deletion, preferences | REWRITE (Phase 2) | → `/me`, `/me/consents`, `/me/data-requests` with `ConsentRecord`/`DataRequest` per `04` §2. Keep the export/deletion logic and the tests' intent |
| Catalog views + serializers | REWRITE (Phase 3) | Endpoints and shapes per `05` §2.5. Keep the ETag/cache mixin idea |
| `/api/v1/` browser + `/api/v1/mobile/` allauth headless mounts | DELETE / defer | Web uses allauth views (ADR-024). The headless `app` client is re-mounted when Flutter starts |
| Tests `test_contract`, `test_health` | KEEP (adapt) | Rewrite the assertions to the new envelope |

## 5. `configuration` → becomes `localization` (+ audit → `core`)

| Item | Verdict | Notes |
|---|---|---|
| `Language`, `Currency`, `CurrencyRate`, `TranslationKey`, `Translation` | KEEP + adjust | Closest match to the docs (ADR-025). Changes: uppercase enums (LTR/RTL, BEFORE/AFTER); `Translation.key` duplicate char field → drop (FK only); add `published_by/at`; CurrencyRate immutable + `created_by`; add `Country`, content-translation rows (ADR-026/027) |
| `SiteConfiguration` | KEEP (rename) | → `LocalizationSettings` + `auto_publish_machine` |
| `FeatureFlag` | DELETE | → django-waffle (`13` §8) |
| `audit.AuditEvent` (append-only queryset) | REWRITE → `core` | Fields per `04` §1 (actor_type/actor_id, target_type/target_public_id, before/after redacted, ip_prefix). Keep the append-only guards |
| `services.translated_text` | REWRITE | → `localization.selectors.t()`. Fallback: requested → default language → source (it falls back to `"en"`/key now). Keep the version-key cache invalidation |
| `services.convert_money` | KEEP + adjust | → `format_money` (original + optional estimate, stale → none) |
| `services.seed_defaults`, `seed_configuration`, `seed_roles` commands | REWRITE | Idempotent seeds of `en`/`USD`/countries; roles = the 6 groups of `09` §3 (Codex seeds only 3) |
| `prepare_local_storage` | REWRITE | → MinIO bucket init per ADR-008 (5 buckets) |
| `forms.py` | REWRITE | Control forms per module, calling services |
| Tests `test_phase2_localization_currency`, `test_phase2_configuration`, `test_foundation`, `test_operations` | KEEP (adapt) | Good coverage of fallback, XSS escaping, placeholders, default races, stale rates, CSV import. Port them to the new names |
| Migrations 0001–0007 | DELETE | Fresh migrations (§1) |

## 6. Accounts (`src/services/accounts`)

| Item | Verdict | Notes |
|---|---|---|
| `User` | REWRITE | Per `04` §2: CITEXT email, `status`, `email_verified_at`, `display_name`, `locale`, `timezone`=UTC, `display_currency`, `country`, `deleted_at`, `public_id`. Remove `user_type`, `phone_number`, `profile_image` (django-resized), `description`, `allowed_actions`, `get_action_urls`, the `save()` override |
| `ConsentRecord` | REWRITE | Subject-based (user or guest), purposes per `04` §2, `source`. Keep the immutability guards |
| `AccountDeletionRequest` + `tasks.process_due_account_deletions` | REWRITE | → `DataRequest` (EXPORT/DELETION) + F9 flow. Keep the grace-period logic |
| Staff user CRUD views/forms/templates, group views, `decorators`, `mixins`, `filters`, `tokens`, `validators`, `admin.py`, `signals.py` | DELETE | Replaced by control screens (P2-T13) and allauth |
| `CrossAuthView` login routing | REWRITE | Staff → `/control/` (MFA), users → account page |
| Missing: `UserSessionMeta`, `GuestSession`, guest merge, Argon2, 6-role matrix | NEW (Phase 2) | |

## 7. Catalog (`src/catalog`)

| Item | Verdict | Notes |
|---|---|---|
| Models (`Brand`, `Category`, `Product`, `Variant`, `Offer`, `ProductMedia`, `TryOnAsset`, `AssetVersion`, `QAReview`) | REWRITE (Phase 3/6) | Field sets, enums and states differ from `04` §3/§5 (e.g. `Product.name` vs `title`, a generic DRAFT/PUBLISHED status vs the Product machine, `Offer.original_price` Decimal(14,4) + FK currency vs `amount`/`currency`, no `public_id`, `TryOnAsset` per variant vs 1-1 product, `QAReview` without checklist) |
| Ingestion models in `catalog` (`MerchantSource`, `ImportRun`, `SourceProductRecord`, `TaxonomyMapping`) | REWRITE → `ingestion` app | Per `04` §4. `SourcePolicy`, `DeadLetterRecord` and `CategoryMapping` are missing |
| `CatalogAlert`, `CatalogSnapshot`, `DuplicateReview` | REWRITE / reassess | Not in `04`. Snapshot-rollback and dedupe ideas are useful (the P3 exit gate asks for a "last-good rollback"). Add them only via an open question/ADR, never silently |
| `services.ingest_normalized_records` + `payload_hash` + `rollback_to_last_good_snapshot` | REWRITE (reuse logic) | → `ingestion.services.run_source` / `catalog.services.upsert_from_normalized`. Reuse the hash-dedupe and transactional upsert logic and tests |
| `adapters.ManualJSONAdapter` | REWRITE | → `ingestion/adapters/base.py` + a CSV/XML feed adapter (P3-T05) |
| `forms.MerchantSourceForm` | REWRITE | Control screens |
| Tests `test_ingestion`, `test_models`, `api/test_catalog_api` | KEEP (adapt) | Idempotency and currency-preservation cases carry over |
| Migrations 0001–0003 | DELETE | Fresh migrations |

## 8. Website and control (`src/website`, `templates`, `static`, `ui`)

| Item | Verdict | Notes |
|---|---|---|
| `website/control.py` (495 lines: every console view in one module, ORM writes, audit in views) | REWRITE → `apps/control` | Per ADR-023 and `08` §7: one module per area, services only, role checks per `09` §3. Reuse: the permission gating pattern, `never_cache`, reauth usage, CSV import/export, session revoke, status probes |
| `templates/control/rizz/*` (base, partials, 11 pages) + `static/control/*` | KEEP (restyle text) | The real Rizz shell integration. Every literal string moves to translation keys; page templates are reorganized per module |
| `templates/storefront/home.html` + `static/storefront/*` (Pixio css/fonts/icons/js) | KEEP | Pixio base. Only the home page exists; the rest is Phase 4. Literal strings → translation keys |
| `website/views.HomeView`, `website/urls.py` | REWRITE → `apps/website` | i18n URL prefixes, selectors |
| `website/templates/website/{base,index}.html`, `templates/base.html`, `templates/include/*`, `templates/dev/*`, `static/core/*` (256 files), `static/dev/*` (51 files) | DELETE | Boilerplate theme (not Pixio/Rizz). Check each file is unreferenced before removal |
| `templates/account/*`, `templates/socialaccount/*`, `templates/allauth/*` | REWRITE | Restyle with Pixio (users) / Rizz (staff login); texts via translation keys. Email templates → `content.EmailTemplate` (ADR-026). Delete `complete_profile_vendor.html` and `download_app.html` (not in scope) |
| `templates/403/404/500.html`, `messages.html`, `robots.txt` | REWRITE | Pixio errors, translated; robots per P4-T08 |
| `ui/` (package.json, SCSS build for Rizz, `build-vendors.mjs`) | KEEP + extend | Becomes the `ui/` toolchain of `13` §1: add the Pixio SCSS if needed, vendor copies of three/mediapipe/model-viewer/htmx, vitest, eslint |
| `website/signals.py` | DELETE | Signals are forbidden (`13` §2) |

## 9. Boilerplate apps

| App | Verdict | Notes |
|---|---|---|
| `src/services/management` (Country, State, Industry, Platform, AnnualIncome + CRUD) | DELETE | Not in the architecture. Countries are rebuilt as `localization.Country` (ADR-027) |
| `src/services/dashboard` | DELETE | The legacy `/dashboard/` redirect is not needed |
| `src/apps/whisper` (EmailNotification, NotificationService, `/whisper/`) | DELETE | Emails go through `content.send_email` + EmailTemplate (ADR-026), queue `notifications` |

## 10. Violations of `CLAUDE.md` "never do" rules found in the code

| Rule | Where |
|---|---|
| #12 business logic in views/models `save()`/signals | `website/control.py` writes, `User.save()`, `Application.save()`, several `signals.py` |
| #14 integer PKs exposed | Control URLs `<int:pk>`, API objects |
| #16 `django.contrib.admin` installed | `INSTALLED_APPS` (not mounted, but installed; several `admin.py`) |
| #18 hardcoded business values/text | `Application` defaults, `TIME_ZONE=Asia/Karachi`, the `"en"` fallback literal, every template string |
| #19 template demo content | `static/core`, `static/dev`, `templates/dev`, `templates/include` |

## 11. Porting order (Phase 1)

1. P1-T01 skeleton: `backend/` (config + empty apps), `ui/`, `infra/`, `spikes/`, Makefile, new pyproject/uv.lock.
2. P1-T02/T03 settings + `core` (BaseModel, public_id, errors, audit, idempotency, state, locks, subjects),
   porting the request-ID middleware and health probes.
3. P1-T04–T07 Celery queues/beat, storage buckets, structlog/Sentry/OTel/metrics, schema check.
4. P1-T13 `localization` (ported Codex models + Country + i18n engine + seeds + `/bootstrap`) with the ported tests.
5. P1-T08/T14 website and control shells (ported Pixio/Rizz assets, translated strings), dashboard/status/audit.
6. P1-T09/T10 compose (MinIO, mailpit, beat) + CI.
7. Delete the legacy `root/` and `src/` once each KEEP item is ported and its test is green.
8. Phases 2 and 3 port the accounts/catalog REWRITE items with their tests.

## 12. Founder decisions (resolved 2026-09-30)

- D-A: **Accepted** — fresh migrations; local DB discarded.
- D-B: **Accepted** — ADR-028 adds rollback snapshots, duplicate merge and catalog alerts to Phase 3.

Original request:

- **D-A:** Fresh migrations and discarding the local database (recommended; nothing is in production).
- **D-B:** Catalog extras not in the docs (`CatalogSnapshot` rollback, `DuplicateReview` merge, `CatalogAlert`
  price/drop alerts): keep them as a Phase 3 proposal (a new ADR plus `04` additions), or drop them.
