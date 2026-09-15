# Phase 1 engineering foundation

Status: IN PROGRESS - initial integration increment complete, full exit gate pending.

Phase 0 revised technical gate reviewed 2026-09-16: GO. Theme inspection,
architecture/API draft, localization/currency design and AR lab exist. Owner
explicitly deferred business gates; real AR benchmarks remain Phase 6 evidence.

Implemented in this increment: namespaced supplied Rizz SCSS and Pixio CSS/fonts,
responsive Django shells at / and staff-only /control/, removed stock admin URL,
language/currency/translation models, singleton protected defaults, reversible
schema migration and idempotent English/USD data seed, read-only /api/v1/bootstrap/,
OpenAPI and JSON request logs, CI definition and authorization/invariant tests.

Startup: `uv sync --extra dev --locked`, `uv run python manage.py migrate`,
`uv run python manage.py runserver`. Create staff locally through interactive
`python manage.py createsuperuser`; no default account/password is seeded.
Build theme CSS with `cd ui`, `npm ci --ignore-scripts`, `npm run build`.
Language/currency editors, publishing, roles and MFA remain Phase 2.

Rollback: revert application commit and migrate configuration to zero only in a
disposable development database. Production rollback must restore a verified
backup if new configuration data exists; do not drop tables holding user data.
The seed reverse is a no-op to avoid deleting modified defaults on code rollback.

Remaining phase gate: actual browser review, CI execution, PostgreSQL/Redis/storage
integration smoke test, staging TLS deployment and rollback rehearsal. Local SQLite
tests and a committed CI file are not proof that these deployment checks passed.

Verification: 20 pytest tests passed; Ruff, Bandit, migration consistency and
OpenAPI validation passed. Local HTTP homepage/bootstrap and both theme CSS
requests returned 200. Browser integration unavailable in this session; Docker,
PostgreSQL and Redis executables were not found on this machine. No CI was pushed
or executed remotely. A complete production error envelope and storage/queue
readiness still need implementation before phase sign-off.

Windows note: this machine inherits DEBUG=release, which disables development
static serving. For local testing use `$env:DEBUG='True'` before runserver.
Port 8000 belongs to another project; this increment was checked on 8017.
Production DEBUG must stay false and static assets must use configured hosting.
