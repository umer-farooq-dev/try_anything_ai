# Phase 1 operations

## Local development

Follow README setup, then open http://127.0.0.1:8017/. `/control/` needs an
active staff account with `configuration.view_siteconfiguration` permission
(or a superuser). No default password or account is seeded. Baseline groups
are created idempotently; no users are automatically assigned to them.
Language/currency editors, full role matrix and MFA are Phase 2.

`python manage.py check_services` checks configured dependencies. With local
SQLite/filesystem/locmem settings, broker checking is explicitly disabled.
`--roundtrip` requires a real running Celery worker; eager execution does not pass.

## Full local stack / CI

Use Docker Compose with test data only:

```sh
docker compose up --build --wait --wait-timeout 240
docker compose exec web python manage.py check_services --roundtrip
docker compose --profile test run --build --rm tests
docker compose down
```

Includes PostgreSQL, Redis, Celery and Moto S3. Only web port 8017 is published
on loopback. Storage emulator data is ephemeral; database/cache volumes persist.
Never use the emulator, fixture passwords or local container settings in production.
The PostgreSQL test runner creates a separate test database. Round trips write
unique health keys and clean up only their own cache/storage records.

CI validates locked dependencies, tests, security, migration consistency, schema
drift, theme/static build and full service round trips. A workflow definition
is not evidence of a successful remote CI run. Nothing was pushed for this task.

## Release and rollback checklist (requires deployment target)

1. Provision PostgreSQL, Redis, private S3-compatible storage and TLS ingress.
   Store secrets outside git. Use `ENVIRONMENT=production`, explicit hosts and
   HTTPS CSRF origins, strong random secret and `USE_S3=True`. Trust forwarded
   HTTPS headers only from an ingress that strips incoming spoofed headers.
2. Build an immutable image, record its digest and previous image digest.
   Run deployment checks and take a database backup before migrations.
3. Apply migrations once as a release job, start web/worker, run readiness and
   `check_services --roundtrip`. Verify signed private media, secure cookies,
   HTTP-to-HTTPS redirect and authorized/unauthorized admin flows.
4. Deploy previous compatible image to rehearse application rollback. Do not
   reverse/drop populated schema merely to roll back code. For incompatible
   schema, restore a verified backup into an isolated database and validate
   data before any production cutover. Record timings and operator approval.

`python scripts/rehearse_migrations.py` performs a fresh, disposable SQLite
configuration migration rollback/reapply, leaving the user's database untouched.
It is not a PostgreSQL backup restore or a staging deployment rehearsal.

## Security boundaries

API failures use a generic problem envelope; validation errors retain field
details, but dependency/500 failures do not expose internal exceptions. Request
IDs and timing are logged; no request bodies or query strings are logged by
the request middleware. Unknown feature flags default off.

Audit records reject normal ORM update/delete and bulk upsert. This is an
application-layer guard, not tamper-proof/WORM storage: privileged raw SQL and
database administrators can change records. Production DB grants and external
immutable log retention belong to deployment hardening.

## Vendor asset adaptations

Rizz and Pixio sources remain user-supplied assets with their original licenses;
open-source backend libraries do not imply that commercial themes are free.
Imported missing Pixio icon families and legacy Bootstrap glyphicons from the
supplied distribution. Removed unavailable optional legacy decorative images
and font formats in favor of existing solid/system-font fallbacks. Rizz's absent
pet background uses its existing solid fallback; available background retained.
Debug sourcemap references are not hashed; actual CSS imports/assets remain
strictly validated by manifest collection. Keep vendor license notices.
