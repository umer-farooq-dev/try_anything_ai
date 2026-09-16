# Phase 2 identity and global administration

Status: local implementation complete; external-provider and final browser
acceptance evidence remain pending.

## Implemented in this slice

- Open-source django-allauth TOTP MFA, single-use recovery-code display and
  tracked user-session management. MFA and session screens inherit the Rizz
  visual system instead of Django's stock administration.
- Deterministic least-privilege Support, Product Admin and Billing Operator role
  matrices. The command never assigns users to roles.
- Permission-separated language, translation, currency, exchange-rate and
  website-default editors in the custom control workspace.
- Draft/published translation states and monotonically increasing edit versions.
  Runtime translation lookup only serves published content and keeps English
  fallback behavior.
- Positive, distinct, time-versioned currency-rate records.
- CSRF enforcement, disabled-default validation, ownership boundary fixes,
  atomic default updates and append-only audit events for configuration writes.
- Authenticated, no-cache account privacy APIs for versioned consent history,
  credential-free JSON data export, and a cancellable 30-day deletion schedule.

## Remaining Phase 2 work

- Google OAuth deployment credentials and redirect-domain verification. The
  provider integration exists but cannot be live-tested without owner secrets.
- Browser acceptance for MFA QR/recovery-code and responsive editor screens.

No production credentials are committed. Email verification remains skipped only
in local development; the base/production setting is mandatory verification.

## Local verification

- 53 pytest tests plus 40 static-asset subtests pass.
- Ruff, Bandit, Django system checks, migration-drift checks and strict OpenAPI
  validation pass.
- MFA and tracked-session migrations plus both Phase 2 application migrations
  apply successfully to the local database.
- Production TLS/cookie/HSTS enforcement remains in `settings/production.py`;
  local development intentionally runs over HTTP.
