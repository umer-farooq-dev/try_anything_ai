# ADR-004: Authentication: django-allauth headless, cookie sessions, staff MFA

- **Status:** ACCEPTED (web auth views amended by ADR-024)
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
Need email/password, Google sign-in, verification, reset, session list/revoke, MFA for staff; web now, Flutter later.

## Decision
- django-allauth: web uses its server-rendered views (`/accounts/...`) styled by the original storefront system (ADR-024/ADR-037);
  headless `app` client reserved for Flutter.
- Email is the login identifier; email verification mandatory before paid checkout.
- Google: scopes `openid email profile`; store provider subject; **no silent merge** with an existing
  password account — user must log in and link.
- Session meta (`UserSessionMeta`) enables list/revoke; revoke = delete Django session + mark revoked.
- Staff: allauth MFA (TOTP) mandatory for any user with `is_staff` before any `/control/` page (ADR-023);
  re-auth (≤10 min) for sensitive control actions.
- Password hashing: Argon2 (`argon2-cffi`).
- Login throttle: 5/min per IP prefix + 10/hour per email hash; generic error messages.

## Consequences
+ Mature, maintained, SPA-friendly. - Must follow allauth headless API paths (documented in `05-api-spec.md`).

## Alternatives considered
dj-rest-auth + simplejwt (rejected for web: token storage in browser).
