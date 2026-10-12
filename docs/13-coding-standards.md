# 13 — Coding Standards & Repository Layout

## 1. Repository layout (only these top-level folders)
```
tryanything/
├── CLAUDE.md
├── Makefile
├── docker-compose.yml
├── .env.example
├── .github/workflows/        ci.yml, deploy-staging.yml, release.yml
├── docs/                     (this pack) + qa/ evidence
├── spikes/                   Phase 0 throwaway experiments (never imported)
├── infra/                    docker/ (Dockerfiles), k6/, scripts/
├── gpu_service/
│   ├── pyproject.toml
│   └── gpu_service/          main.py, auth.py, routers/{vton,image_to_3d,bg_remove}.py, models/, storage.py
├── ui/                       Node toolchain only: SCSS build (original storefront/Rizz technical assets), vendor copy, vitest, eslint (see 08 §2)
└── backend/
    ├── pyproject.toml, uv.lock, manage.py, .importlinter
    ├── config/
    │   ├── settings/{base,local,test,staging,production}.py
    │   ├── urls.py, celery.py, wsgi.py, asgi.py
    ├── apps/
    │   ├── core/ localization/ content/ accounts/ catalog/ ingestion/ assets/ subscriptions/ billing/
    │   ├── tryon/ affiliate/ engagement/ analytics/ partners/
    │   ├── website/          public pages (original storefront) — views/templates only (ADR-024/ADR-037)
    │   └── control/          staff control console (Rizz) — views/forms/templates only (ADR-023)
    ├── templates/            storefront/ control/ errors/ (see 08 §2)
    ├── static/               storefront/ control/ (built vendor files are generated, not hand-edited)
    ├── e2e/                  Playwright journeys
    └── scrapers/             Scrapy project: settings.py, items.py, pipelines.py (JSONL out), spiders/<source>.py
```

### 1.1 Inside every Django app
```
apps/<app>/
  __init__.py, apps.py
  models.py            # or models/ package when > 400 lines
  enums.py             # TextChoices
  schemas.py           # pydantic schemas for JSON fields / external payloads
  services.py          # commands: write logic, transactions, side effects (or services/ package)
  selectors.py         # read-only queries returning querysets/dataclasses
  state.py             # state machine definitions (if the app has statuses)
  api/
    serializers.py     # input validation + output shaping only
    views.py           # thin: parse → call service/selector → serialize
    urls.py
    permissions.py
  tasks.py             # Celery tasks: thin wrappers calling services
  migrations/
  tests/ factories.py, test_*.py
```

## 2. Layering rules
- **Views**: authentication/permission classes, call exactly one service or selector, return serializer data.
  No ORM writes in views.
- **Serializers**: validation of input shape; no DB writes (`create/update` not used — call services).
- **Services**: keyword-only args, type hints, `@transaction.atomic` where multiple writes, raise domain
  exceptions from `core.exceptions` (e.g. `QuotaExceeded`, `EntitlementDenied`, `InvalidStateTransition`),
  write `AuditEvent` for staff/security-relevant actions, enqueue tasks with `transaction.on_commit`.
- **Selectors**: always `select_related/prefetch_related` for list endpoints; no N+1 (tests use
  `django_assert_max_num_queries`).
- **Tasks**: `@shared_task(bind=True, acks_late=True, max_retries=N, autoretry_for=(RetryableError,),
  retry_backoff=True, retry_jitter=True)`; payload = public IDs; first line loads object and re-checks state
  (idempotency).
- **Cross-app calls** only via the other app's `services`/`selectors`. Enforced by import-linter contracts.
- **Signals**: forbidden except allauth adapter hooks and `post_migrate` seeds.
- **No `admin.py`**, `django.contrib.admin` not in `INSTALLED_APPS` (ADR-023). Staff screens live in `control`.
- **Website/control views** follow the same rules as API views: permission check, one service or selector
  call per action, render a template. Every user-visible string goes through the translation tag (ADR-025).

## 3. Key service signatures (must exist with these names)
```python
# core
core.subjects.get_subject(request) -> Subject | None
core.subjects.register_subject_transfer(name, fn)  # apps owning subject rows register their guest→user move in ready()
core.idempotency.run_idempotent(*, scope, subject, key, request_hash, fn) -> Response
core.locks.lock(key: str, ttl: int = 300) -> ContextManager[bool]

# accounts
accounts.services.create_guest_session(*, request) -> GuestSession
accounts.services.merge_guest_into_user(*, user, guest) -> MergeResult
accounts.services.record_consent(*, subject, purpose, granted, policy_version, source) -> ConsentRecord
accounts.services.request_data_export(*, user) / request_deletion(*, user) -> DataRequest

# subscriptions
subscriptions.services.entitlements.decide(*, subject, feature, brand=None, category=None, mode=None) -> Decision
subscriptions.services.usage.reserve(*, subject, feature, amount=1, idempotency_key, reference) -> Reservation
subscriptions.services.usage.commit(*, reservation_id) / release(*, reservation_id, reason)
subscriptions.selectors.effective_plan_version(*, subject, at=None) -> PlanVersion
subscriptions.services.plans.publish_version(*, plan_version, actor) -> PlanVersion

# localization
localization.selectors.t(key, *, language, **params) -> str          # requested → default language → English source
localization.selectors.resolve(*, request) -> ActiveLocale            # language + display currency (05 §1.2)
localization.services.format_money(*, money, locale, display_currency=None) -> MoneyDisplay  # original + optional estimate
localization.services.publish_translation(*, translation, actor) -> Translation
localization.services.set_defaults(*, language=None, currency=None, actor) -> LocalizationSettings
localization.selectors.resolve_country(*, request) -> Country | None
localization.services.translate_content(*, owner_type, idents, languages=None) -> int   # ADR-026; owners via localization.translatable
localization.providers.base.TranslationProvider.translate(*, texts, source_lang, target_lang) -> list[str]
catalog.selectors.available_in(qs, *, country) -> QuerySet                       # ADR-027, used by every product selector
content.selectors.page(*, slug, language) -> RenderedPage
content.services.send_email(*, key, to_user, context) -> None                     # language = recipient's

# catalog / ingestion
catalog.services.upsert_from_normalized(*, source, item: NormalizedProduct) -> UpsertResult
catalog.services.quality.score(*, product) -> int
catalog.selectors.product_list(*, filters: ProductFilters) -> QuerySet
ingestion.services.run_source(*, source, kind) -> ImportRun
ingestion.normalizers.normalize(*, source, raw: RawProductItem) -> NormalizedProduct

# assets
assets.services.request_generation(*, product, media=None, actor) -> AssetGenerationJob
assets.services.approve(*, version, reviewer, checklist, notes) / reject(...) / publish(*, version, actor) / rollback(...)
assets.validators.run_all(*, glb_path, category_kind, dimensions) -> ValidationReport

# tryon
tryon.services.start_live_session(*, subject, product, variant, device_class, idempotency_key) -> TryOnSession
tryon.services.create_upload(*, subject, content_type, bytes, reuse_allowed) -> (VtonUpload, SignedPut)
tryon.services.create_job(*, subject, upload, product, variant, idempotency_key) -> TryOnJob
tryon.providers.base.InferenceProvider.vton(...) / image_to_3d(...) / remove_background(...)

# billing
billing.providers.base.BillingProvider (ADR-017)
billing.services.handle_webhook(*, provider, raw_body, headers) -> PaymentEvent
billing.services.sync_subscription(*, provider, provider_subscription_ref) -> Subscription

# affiliate
affiliate.services.mint_redirect_token(*, offer, page_context) -> str
affiliate.services.resolve_redirect(*, token, request) -> str (URL)
```

## 4. Naming
- Python: snake_case, classes PascalCase, enums UPPER_SNAKE values; URLs kebab-case plural nouns.
- JSON fields snake_case; IDs always `public_id` exposed as `id`.
- Celery task names `<app>.<verb>_<noun>` (e.g. `ingestion.sync_source`).
- Templates: kebab-case file names; website under `storefront/`, console under `control/`.
- JS: ES modules, camelCase file names, named exports, JSDoc on exports; event names from `analytics` enum.
- Translation keys: `<namespace>.<key>` snake_case, e.g. `pdp.buy_button`, `guide.step_back`.

## 5. Errors & logging
- Domain exceptions map to error codes in `05` §1.3 in one place (`core/api/exceptions.py`).
- `logger = structlog.get_logger(__name__)`; log events as `logger.info("vton.job.succeeded", job=job.public_id,
  gpu_seconds=...)`. Never log request bodies of auth, uploads, webhooks.

## 6. Migrations
- One migration per logical change; no data migration mixed with schema change.
- Zero-downtime: add nullable → backfill task → enforce; never rename a column in one step.

## 7. Git
Branch `p<phase>-t<task>-<slug>`; Conventional Commits (`feat(tryon): ...`); PR template includes task ID,
acceptance criteria checklist, schema diff, screenshots for UI.

## 8. Feature flags (django-waffle) — exact names
`auto_translate` (switch), `vton_enabled` (switch), `vton_guest_demo` (switch), `asset_factory_enabled` (switch), `live_tryon_watch` (flag),
`live_tryon_earrings` (flag), `recommendations_enabled` (switch), `guest_captcha` (switch),
`partner_reports` (switch), `maintenance_mode` (switch).

## 9. Approved dependencies
Backend: Django, djangorestframework, drf-spectacular, django-allauth[headless,mfa,socialaccount],
django-environ, django-storages[s3], boto3, gunicorn, whitenoise (static files, ADR-024), psycopg[binary], celery[redis], django-celery-beat, redis,
django-waffle, django-cors-headers, structlog, sentry-sdk, opentelemetry-*, django-prometheus, argon2-cffi,
pydantic, python-ulid, Pillow, python-magic, clamd, httpx, import-linter, mediapipe (CPU, server-side person
detection for image classification and upload validation only);
ingestion: scrapy, scrapy-playwright, playwright, extruct, price-parser, w3lib;
assets: trimesh, pygltflib, numpy (gltf-transform via Node CLI in assets image);
tests: pytest, pytest-django, pytest-xdist, factory-boy, hypothesis, freezegun or time-machine, moto, schemathesis;
tooling: ruff, mypy, django-stubs, djangorestframework-stubs, pre-commit, pip-audit.
content: markdown-it-py (HTML disabled). Translation providers (DeepL, Google v2): plain HTTPS via requests, no SDK (OQ-11).
gpu_service: fastapi, uvicorn, pydantic, httpx, torch, rembg, TRELLIS.2 (pinned commit), FASHN VTON (pinned, if self-hosted).
Website/console (browser, vendored at pinned versions by `ui/`): three, @mediapipe/tasks-vision,
@google/model-viewer, htmx.org, @sentry/browser, web-vitals, plus the vendor libraries shipped inside the
supplied technical assets from FrontendWebsite and Rizz (Bootstrap etc.) — only those actually used by kept pages; FrontendWebsite/Pixio is not the final public visual design.
`ui/` tooling: sass, vitest, jsdom, eslint, prettier. E2E: pytest-playwright (Python).
Anything else → open question.
