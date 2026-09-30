# ADR-031: Business integrations are configured in the control console, encrypted at rest

- **Status:** ACCEPTED (amends docs/09 §4 "secrets only via environment")
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
The founder requires that everything the business controls is set up in the control console, with nothing
hardcoded and nothing to edit in `.env` — starting with Google sign-in (client ID/secret and an on/off switch).
docs/09 §4 required all secrets to come from the environment/secret manager, and the console must never
display a secret.

## Decision
- **Infrastructure secrets stay in the environment** (secret manager): `SECRET_KEY`, `DATABASE_URL`, broker,
  storage keys, Sentry DSN — what the app needs to boot.
- **Business integration credentials are entered in the control console** (`System settings`), starting with
  third-party sign-in (`accounts.LoginProviderConfig`: provider, enabled, client_id, secret_encrypted).
  Later integrations (payment gateway, email/MT providers) follow the same pattern.
- Secrets are **encrypted at rest** with Fernet (`core.crypto`), keys derived from `SECRET_KEY` (+
  `SECRET_KEY_FALLBACKS` for rotation) — no extra infrastructure secret.
- Secrets are **write-only** in the console: never rendered back, only "a secret is saved"; a blank field keeps
  the stored value. A provider cannot be turned on without complete credentials.
- Every change is **audited** without the secret; the screen needs `accounts.change_loginproviderconfig`
  (matrix in P2-T10) and, from P2-T10, re-authentication.
- allauth reads apps through `SocialAccountAdapter.list_apps` from these rows; a provider that is off shows no
  button on sign-in/sign-up and its login URL does not work.
- `/accounts/` is unprefixed (ADR-026 exception) so OAuth callback URLs registered with providers and links in
  emails do not vary by language; the page language comes from the viewer's preference.

## Consequences
+ The founder configures integrations without deployments; no secrets in `.env` for business features.
- Rotating `SECRET_KEY` needs the old key in `SECRET_KEY_FALLBACKS` until secrets are re-saved.
- A database dump contains encrypted secrets: backups remain access-controlled.

## Alternatives considered
Environment variables per provider (rejected by the founder); plaintext allauth `SocialApp` rows (no encryption,
secret visible to anyone with DB read access).
