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
Copy-Item .env.example .env
uv sync --extra dev
.venv\Scripts\python.exe manage.py migrate
.venv\Scripts\python.exe manage.py createsuperuser
.venv\Scripts\python.exe manage.py runserver
```

The default local configuration uses SQLite, console email, and an in-memory
cache. Do not put real credentials in `.env` or commit that file.

## Docker setup

Docker Compose starts PostgreSQL, Redis, the Django web process, and a Celery
worker:

```powershell
docker compose up --build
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
- `GET /api/v1/health/ready/` - database readiness
- `GET /api/schema/` - OpenAPI schema
- `GET /api/docs/` - interactive API documentation
- `/admin/` - Django administration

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

