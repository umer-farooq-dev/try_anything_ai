# Phase 2 — Accounts, guest sessions, consent, RBAC, secure control console & localization editors

| Field | Value |
|---|---|
| Release | R0 |
| Effort | 2–3 weeks |
| Depends on | Phase 1 |
| Docs to read | 04 §2, 05 §2.2–2.4, 06 (data request), 07 F1/F4/F9, 09, ADR-004/005 |

## Goal
Guests can use the site safely with limits; users can sign up, sign in (email or Google), manage sessions and privacy; staff access is role-separated with MFA.

## Out of scope
- Plans/quotas (Phase 5 — here only the guest session and subject resolution). - Billing.

## Tasks
| ID | Task |
|---|---|
| P2-T01 | Custom User model (`04` §2) + allauth config (server-rendered views, ADR-024; headless `app` client later for Flutter), Argon2 |
| P2-T02 | Email verification, password reset, login throttles (ADR-004), generic errors |
| P2-T03 | Google provider (scopes openid/email/profile), no silent merge; link/unlink from security page; credentials + on/off in control `System settings → Third-party login` (ADR-031) |
| P2-T04 | UserSessionMeta + list/revoke (own model and `SessionMetaMiddleware`; `allauth.usersessions` is not used because it stores the raw session key, full IP and full UA, against `04` §2 / `09` §1) |
| P2-T05 | GuestSession + `POST /guest/session` + cookie + `core.subjects.get_subject` real implementation |
| P2-T06 | `merge_guest_into_user` + allauth adapter hook (F4) |
| P2-T07 | ConsentRecord + `/me/consents` + policy version setting |
| P2-T08 | Guest risk score + CAPTCHA integration behind `guest_captcha` (OQ-5) |
| P2-T09 | **DEFERRED (founder, 2026-10-01).** DataRequest export/deletion (F9) with re-auth. For now users cannot export data or delete their account themselves; account status is managed by staff (P2-T13 users screen: Active / Suspended). Revisit before launch in markets that require it |
| P2-T10 | Staff groups + permissions seed (matrix `09` §3); allauth MFA mandatory for staff before any `/control/` page; control env banner; re-auth decorator. *Plus (founder, 2026-10-01): System settings → Admins — list / add / edit / delete staff with roles; no admin sign-up.* |
| P2-T11 | Website (Pixio): allauth templates for login, signup, verify, reset, Google callback, MFA, reauth; account/security, account/privacy pages; consent sheet JS module |
| P2-T12 | Purge tasks: expired guests, revoked session meta (`09` §1). *One daily task `accounts.purge_stale_sessions` (Beat row seeded on migrate, 03:30 UTC): guests 90 d after expiry, session meta 90 d after revoke or last seen, expired Django sessions. ConsentRecords are never purged.* |
| P2-T13 | Control: users & sessions (view, suspend, revoke), consents/data requests (view), roles matrix (read-only). *Users list + search + Active/Suspended toggle done early (founder, 2026-10-01). User detail page: sessions (sign out one / all), consent state + history. Data requests view waits on P2-T09. Roles page under System settings is generated from `accounts/roles.py` `MATRIX`.* |
| P2-T14 | Control: languages (add/edit/enable), translation keys, translations (draft/publish, CSV import/export, coverage per language), currencies, currency rates, countries, default language/currency (Super Admin + re-auth) — all audited. *New languages/currencies start disabled; language codes must be ones Django's i18n engine knows (`settings.LANGUAGES`). Translation keys are code-declared (read-only in the console); staff translate them.* |
| P2-T15 | `content` app: ContentPage, EmailTemplate + translations, safe markdown rendering, control screens; all account emails (verify, reset, security notices) sent from EmailTemplate in the recipient's language. *Email keys + placeholders are declared in `content/emails.py` and seeded on migrate; staff own the wording. The website `/<lang>/pages/<slug>/` route exists already (P4-T07 adds footer links/styling). Emails are sent in-request until OQ-6 (provider) — reset/verify tokens must not sit in the broker.* |
| P2-T16 | `TranslationProvider` interface + FakeTranslationProvider; `localization.translate_content` task (F11); control translation review queue (DRAFT/outdated rows per language); real provider once OQ-11 is resolved. *OQ-11 resolved: DeepL and Google both implemented; System settings → Machine translation picks one + key (ADR-031). Owners register in `localization.translatable` (UI keys, pages, emails). LEGAL pages never auto-publish. Localization → Translation review lists drafts/outdated per language with "Translate missing". Enabling a language queues its translation.* |

## Acceptance criteria (Given / When / Then → automated test per line unless marked MANUAL)
- Given unknown and known emails, when password reset requested, then identical response body and timing class.
- Given 6 failed logins in 1 min from one IP prefix, then 429 RATE_LIMITED.
- Given Google login whose email equals an existing password account, then no automatic merge; user sees link instruction.
- Given guest A's favorite, when guest B requests it, then 404.
- Given a guest with favorites and history, when they sign up, then items belong to the user and guest `merged_into` set; running merge twice changes nothing.
- Given 11 guest-session creations from one IP prefix in an hour, then the 11th is 429.
- Given staff user without MFA, when accessing any `/control/` page, then MFA enrollment enforced.
- Given each role, when calling every staff action, then allowed exactly per matrix (parametrized test).
- Given consent revoked, then latest ConsentRecord granted=false and earlier records unchanged.
- ~~Given deletion request verified, then user anonymised, sessions revoked, evidence recorded.~~ (P2-T09 deferred)
- Given staff suspends a user, then status SUSPENDED, the user cannot sign in, all sessions are revoked, audited.
- Given a translation whose placeholders differ from the key, then publish is rejected.
- Given a translation value containing `<script>`, then pages render it escaped.
- Given the default language/currency, then it cannot be disabled or deleted.
- Given two concurrent default-currency changes, then exactly one LocalizationSettings row with one default.
- Given CurrencyRate rate ≤ 0 or base = quote, then rejected; given an expired rate, then no estimate is shown.
- Given a role without localization permission, then control localization screens and actions return 403.
- Given a MANUAL translation and a changed source text, then the MANUAL row is kept and flagged `is_outdated`; no MACHINE row replaces it.
- Given `auto_publish_machine=false`, then machine translations are DRAFT and not served.
- Given a user with locale `fr`, then the verification email uses the French EmailTemplate translation, else the default language.
- Given markdown with `<script>` or `javascript:` links in a ContentPage, then the rendered page contains neither.
- E2E: guest opens site → signup → verify email (mailpit) → login → revoke other session.

## Exit gate
Security review of auth/guest flows passes; matrix test green; consent immutable; deletion auditable.
