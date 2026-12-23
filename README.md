# TryAnything AI

> Open-source virtual try-on for fashion e-commerce: live on-device try-on (MediaPipe + three.js) for glasses,
> jewellery and 3D garments, AI photo try-on, multi-brand catalogue import and admin console. Django + DRF.

**Open-source virtual try-on for fashion e-commerce: see glasses, jewellery and clothes on yourself, live in the
browser, before you buy.** Multi-brand catalogue, live camera try-on that runs entirely on the shopper's device,
an optional AI photo try-on, and an admin console to run it all.

[![CI](https://github.com/umer-farooq-dev/try_anything_ai/actions/workflows/ci.yml/badge.svg)](https://github.com/umer-farooq-dev/try_anything_ai/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

## Why

Most virtual try-on today is either a paid SaaS that charges per image or a research model with a non-commercial
licence. Small and mid-size brands (and the developers who build their shops) need something they can **own,
self-host and afford**. TryAnything AI is built on commercially usable open components only, and keeps the
shopper's camera on their own device by default (privacy by design: no video or landmarks are sent to a server).

## What it does

| Area | Status |
|---|---|
| Live try-on for **glasses and sunglasses** (MediaPipe Face Landmarker + three.js, on device) | Working |
| Live try-on for **earrings, necklaces, watches, bracelets, rings** (face / hand landmarks) | Built, being tested |
| Live **3D garment** try-on: rigged T-shirt template driven by MediaPipe Pose, product texture from shop photos | Experimental (behind a switch) |
| **Photo try-on** for clothes (consent, private upload, auto-delete, quotas; provider adapter: self-hosted GPU service or Gemini) | Working, provider optional |
| **Product import** from authorised sources: Shopify stores, schema.org JSON-LD pages, Google Merchant feeds; per-source legal policy, polite crawling, scheduled sync, dead-letter recovery | Working |
| **Control console** for brands, products, sources, 3D assets, try-on tuning, plans, translations | Working |
| Multi-language, multi-currency, country availability, subscription plans and quotas | Working |
| Open-source asset tools: rigged T-shirt generator (Blender Python), photo → texture atlas | Working |

Everything a business controls (texts, prices, limits, thresholds, providers, keys) is edited in the console;
nothing is hard-coded.

## Architecture

- **Backend:** Python 3.12, Django 5.2 LTS, Django REST Framework (OpenAPI via drf-spectacular), PostgreSQL 16,
  Celery + Redis, S3-compatible storage. Code lives in [`backend/`](backend/).
- **Website:** server-rendered Django templates with plain JavaScript ES modules; three.js and
  `@mediapipe/tasks-vision` for live try-on ([`backend/static/storefront/js/tryon/`](backend/static/storefront/js/tryon/)).
- **GPU service (optional):** separate FastAPI service behind an `InferenceProvider` adapter
  ([`gpu_service/`](gpu_service/)): background removal, image-to-3D, photo try-on.
- **Docs and decisions:** architecture pack and ADRs in [`docs/`](docs/) — start with [`docs/README.md`](docs/README.md).

## Quick start (Docker)

Requirements: Docker with Compose v2 (on Apple Silicon, OrbStack or Docker Desktop with Rosetta).

```bash
make up                      # db, redis, storage, api, worker, beat, mailpit, clamav
open http://localhost:8017   # website;  /control/ is the console
```

Create a staff account:

```bash
docker compose -f infra/docker/compose.yml exec api python manage.py createsuperuser
```

Local credentials in `infra/docker/compose.yml` are for development only.

## Development

```bash
cd backend && uv sync          # Python environment (uv)
cd ui && npm ci                # JS tooling (ESLint, Vitest, SCSS)

make lint        # ruff + ESLint
make typecheck   # mypy
make test        # pytest + Vitest
make schema      # regenerate docs/openapi.yaml after API changes
```

CI runs linting, type checks, import contracts, the full test suite (incl. Playwright journeys), an OpenAPI
drift check, a dependency audit, secret scanning and an image build with a vulnerability scan.

## Contributing

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md). Please read the
[Code of Conduct](CODE_OF_CONDUCT.md). Security issues: see [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE). Third-party models and assets keep their own licences; only commercially usable ones are
accepted (see [`docs/qa/phase-14/asset-licence-registry.md`](docs/qa/phase-14/asset-licence-registry.md)).
