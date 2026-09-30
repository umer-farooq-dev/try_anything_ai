# 11 — Infrastructure & Deployment

Cloud provider and region: **ADR-022 (Phase 0)**. Everything below is container-based and provider-agnostic.

## 1. Environments
| Env | Purpose | Data | Payments |
|---|---|---|---|
| local | Docker Compose on dev machine | seed fixtures | provider sandbox / mock adapter |
| staging | Full stack, auto-deploy from `main` | anonymised/synthetic + pilot catalog | sandbox |
| production | Tagged releases only | real | live (after Phase 5 gate) |

## 2. Containers (images built in CI)
| Image | Command | Notes |
|---|---|---|
| `ta-api` | `gunicorn config.wsgi -w 4 -k gthread --threads 4` | serves website pages, API, `/control/`; also used for all Celery workers and beat with different commands. Image build runs `npm ci && npm run build` in `ui/` then `collectstatic` |
| `ta-worker-*` | `celery -A config worker -Q <queues> -c <n> --prefetch-multiplier 1` | ingestion image variant includes Playwright Chromium |
| `ta-beat` | `celery -A config beat --scheduler django_celery_beat.schedulers:DatabaseScheduler` | 1 replica |
| `ta-gpu` | `uvicorn gpu_service.main:app` | CUDA base image; optional in pilot if commercial API wins |
Worker commands:
- worker-default: `-Q default,notifications,billing,analytics -c 4`
- worker-ingestion: `-Q ingestion -c 2` (Scrapy runs in subprocess per task)
- worker-assets: `-Q assets -c 2`
- worker-gpu-dispatch: `-Q gpu-vton,gpu-3d -c 4` (I/O bound: waits on gpu-service/provider)

## 3. Local Docker Compose services
`postgres:16`, `redis:7`, `storage` (moto S3 server, ADR-030) + `storage-init` (`manage.py init_storage` creates buckets), `mailpit` (SMTP catcher), `api`, `worker`
(all queues), `beat`, optional `gpu-mock` (returns fixture images/GLBs; default for local and CI).

## 4. Configuration (environment variables — django-environ)
```
DJANGO_SETTINGS_MODULE, SECRET_KEY, ALLOWED_HOSTS, CSRF_TRUSTED_ORIGINS, CORS_ALLOWED_ORIGINS,
SESSION_COOKIE_DOMAIN, DATABASE_URL, REDIS_URL, CELERY_BROKER_URL,
STORAGE_ENDPOINT_URL, STORAGE_PUBLIC_ENDPOINT_URL (host browsers use for signed URLs; defaults to STORAGE_ENDPOINT_URL), STORAGE_ACCESS_KEY, STORAGE_SECRET_KEY, STORAGE_BUCKET_PREFIX, CDN_BASE_URL,
EMAIL_URL, DEFAULT_FROM_EMAIL, GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET,
GPU_SERVICE_URL, GPU_SERVICE_HMAC_SECRET, VTON_PROVIDER, VTON_API_KEY, ASSET3D_PROVIDER,
BILLING_PROVIDER, <PROVIDER>_API_KEY, <PROVIDER>_WEBHOOK_SECRET,
SENTRY_DSN, SENTRY_BROWSER_DSN, OTEL_EXPORTER_OTLP_ENDPOINT, TURNSTILE_SECRET (or HCAPTCHA_SECRET),
GEO_COUNTRY_HEADER (e.g. CF-IPCountry; empty = no geo), TRANSLATION_PROVIDER, TRANSLATION_API_KEY
```
`.env.example` lists all with dummy values. Real values from secret manager.

## 5. CI/CD (GitHub Actions)
On PR: backend (ruff, mypy, pytest with Postgres+Redis services, `makemigrations --check`, import-linter,
`spectacular --validate`, schema diff vs `main`), ui/static JS (eslint, vitest, `npm run build`), e2e smoke (compose up +
Playwright critical path, gpu-mock), security (pip-audit, `npm audit --omit=dev`, gitleaks, Trivy image scan).
On merge to main: build images tagged `sha`, deploy staging, run migrations (expand-only), smoke tests.
On tag `vX.Y.Z`: promote same images to production with manual approval; migrations run before app rollout;
rollback = redeploy previous tag (migrations are backward compatible — expand/migrate/contract).

## 6. Observability
- Logs: JSON to stdout → platform log sink. Fields: `ts, level, msg, trace_id, request_id, route, status,
  duration_ms, subject_type, task_name`.
- Metrics (Prometheus, `/metrics` on the api container; blocked at the CDN/WAF, scraped only from the private network): HTTP latency/error by route, Celery queue depth & task duration by queue, usage
  reservations open, VTON jobs by status, GPU seconds & cost, ingestion counts & 403/429 ratio, asset review backlog.
- Dashboards: API, Queues, Try-on quality (from events), VTON/GPU cost, Ingestion health, Billing/webhooks,
  Funnel.
- Alerts: API 5xx > 2% 5 min; p95 > 1 s 10 min; queue depth gpu-vton > 50 or oldest > 2 min; source auto-paused;
  webhook failures > 3/h; daily GPU spend > 80% cap; backup failure; disk/DB connections > 80%.

## 7. Backups & DR
Managed Postgres with PITR (target RPO ≤ 15 min, RTO ≤ 4 h); daily logical dump to separate bucket (30 d);
object storage versioning on `public-assets`; quarterly restore drill (Phase 12 first drill).

## 8. Scale path (only when measured)
More api/web replicas → read replica for catalog → separate GPU node pool with autoscaling on queue depth →
OpenSearch → event table partitioning.
