# TryAnything AI

API-first Django foundation for the TryAnything AI fashion discovery and
virtual try-on SaaS. The current delivery scope is the website, staff/admin
workflows, and versioned REST APIs. A mobile client will consume the same APIs
later; no Flutter application is included yet.

## Foundation stack

- Python 3.12 and Django 5.2 LTS
- Django REST Framework and drf-spectacular OpenAPI
- PostgreSQL in shared/production environments; SQLite for quick local work
- Redis and Celery for background jobs
- Django templates for the existing staff UI
- django-allauth for email/password and Google identity
- uv lockfile for repeatable dependency installation

All application libraries are open source. Hosting, email delivery, storage,
GPU compute, and payment processing can still have infrastructure/provider
costs.

## Local setup with uv

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
uv sync --extra dev --locked
.venv\Scripts\python.exe manage.py migrate
.venv\Scripts\python.exe manage.py seed_roles
.venv\Scripts\python.exe manage.py prepare_local_storage
.venv\Scripts\python.exe manage.py createsuperuser
$env:DEBUG = 'True'
.venv\Scripts\python.exe manage.py runserver 8017
```

The default local configuration uses SQLite, console email, and an in-memory
cache. Do not put real credentials in `.env` or commit that file.

## Docker setup

Docker Compose starts PostgreSQL, Redis, the Django web process, and a Celery
worker plus a private, ephemeral Moto S3 emulator (test data only):

```powershell
docker compose up --build
docker compose exec web python manage.py check_services --roundtrip
```

The credentials in `compose.yaml` are for local development only.

## Verification

```powershell
.venv\Scripts\python.exe manage.py check
.venv\Scripts\python.exe manage.py test
.venv\Scripts\pytest.exe
.venv\Scripts\ruff.exe check root src
.venv\Scripts\bandit.exe -r root src -c pyproject.toml
```

## Foundation endpoints

- `GET /api/v1/health/live/` - process liveness
- `GET /api/v1/health/ready/` - database/cache/broker/storage readiness
- `GET /api/v1/bootstrap/` - enabled languages/currencies (English/USD defaults)
- `GET /api/v1/meta/` - API version and request ID metadata
- `GET /api/schema/` - OpenAPI schema
- `GET /api/docs/` - interactive API documentation
- `/control/` - TryAnything AI admin using the supplied Rizz design, permission-protected
- `/` - original TryAnything AI storefront shell; stock `/admin/` is not exposed

See [Phase 1 evidence and outstanding deployment gates](docs/phase-1.md).
The [admin testing guide](docs/rizz-integration.md) lists the Phase 0/1 screens:
live configuration overview, read-only languages/currencies, system checks and
permission-protected activity log. Template demo menus and figures are removed.
API errors use `application/problem+json`; clients should retain `X-Request-ID`.
Regenerate `docs/openapi.yaml` intentionally for API changes; CI rejects schema drift.

## Environment selection

- `ENVIRONMENT=local` loads development settings.
- `ENVIRONMENT=test` loads fast isolated test settings.
- `ENVIRONMENT=production` or `server` loads hardened production settings.

Production requires a strong `SECRET_KEY`, explicit `ALLOWED_HOSTS`, HTTPS,
PostgreSQL, managed secrets, private media storage, and an external CDN/object
storage configuration before launch.

## Project boundaries

- `src/api` - versioned API infrastructure
- `src/core` - shared application utilities
- `src/services/accounts` - identity and staff account management
- `src/services/management` - reference data management
- `src/apps/whisper` - provider-neutral notification records and email sending
- `src/website` - public website templates/views
- `root/settings` - environment-specific configuration

Product modules such as catalog, brands, subscriptions, billing, try-on,
affiliate, assets, and recommendations will be added phase by phase after the
foundation gate passes.
