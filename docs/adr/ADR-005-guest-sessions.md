# ADR-005: Guest sessions via signed HttpOnly cookie

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
Guests must try the product without signup; usage must be limited and mergeable into an account.

## Decision
- `POST /api/v1/guest/session` creates `GuestSession`; response sets cookie `ta_guest` = Django-signed
  `public_id` (HttpOnly, Secure, SameSite=Lax, 30-day expiry). Server stores only `token_hash`.
- Every request without an authenticated user but with a valid `ta_guest` is a **guest subject**.
- Guest plan = `Plan(audience=GUEST)` published version; defaults: 3 live try-ons / rolling 24h, 0 photo try-on
  (admin configurable).
- Abuse: rate limit guest session creation per IP prefix (10/hour); risk score from IP prefix + UA family
  (no invasive fingerprinting); CAPTCHA (Cloudflare Turnstile or hCaptcha — chosen in Phase 2) only when risk ≥ threshold.
- On signup/login, `merge_guest_into_user()` moves favorites, looks, try-on history; idempotent; guest marked merged.

## Consequences
+ No PII for guests. - Clearing cookies resets limit; mitigated by IP-prefix limits.

## Alternatives considered
Anonymous localStorage counter (rejected: client-side trust).
