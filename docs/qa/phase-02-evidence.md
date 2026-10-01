# Phase 2 — evidence and gate record

| Field | Value |
|---|---|
| Decision | **GO** to start Phase 3 (founder, 2026-10-01: "exit gate review kro phir phase3 start kro") |
| Reviewed by | Claude Code, 2026-10-01 |
| Commits | `aefbf77` (P2-T01) … `7f6adc2` (P2-T16); this gate's fixes in the commit that adds this file |
| Deferred | P2-T09 self-service export/deletion (founder decision, OQ-12) |

## Exit gate (phase-02.md)
| Gate item | Result |
|---|---|
| Security review of auth/guest flows passes | PASS after the fixes below |
| Matrix test green | PASS: `test_P2_T10_console_actions_follow_the_matrix`, every role × every console action (28 actions) |
| Consent immutable | PASS: `test_P2_T07_consent_records_are_immutable` (ImmutableModel; revocation = new row) |
| Deletion auditable | N/A: P2-T09 deferred (OQ-12). Staff suspension is audited (`test_P2_T13_ban_…`) |

## Acceptance criteria → tests
| Criterion | Test |
|---|---|
| Reset: identical response for known/unknown emails | `test_P2_T02_password_reset_is_identical_for_known_and_unknown_emails` |
| 6 failed logins / min / IP prefix → 429 | `test_P2_T02_sixth_failed_login_from_one_ip_prefix_is_rate_limited` |
| Google email = password account → no merge | `test_P2_T03_google_email_matching_password_account_is_not_merged` |
| Guest A's favorite, guest B → 404 | **Moves to the phase that builds favorites** (engagement app). Subject isolation itself: `test_P2_T05_get_subject_resolves_guest_user_or_nobody` |
| Guest data moves on signup; merge twice = no change | `test_P2_T06_signup_moves_guest_data_…`, `…_merging_twice_changes_nothing`, `…_concurrent_merges_move_data_once` |
| 11th guest session / IP prefix / hour → 429 | `test_P2_T05_eleventh_creation_from_one_ip_prefix_in_an_hour_is_429` |
| Staff without MFA → enrolment enforced | `test_P2_T10_staff_without_mfa_must_enrol_before_any_console_page` |
| Each role × each staff action per matrix | `test_P2_T10_console_actions_follow_the_matrix` |
| Consent revoked → latest false, earlier unchanged | `test_P2_T07_guest_grants_and_revokes_append_records`, `…_consent_records_are_immutable` |
| Suspend → SUSPENDED, no sign-in, sessions revoked, audited | `test_P2_T13_ban_signs_the_user_out_everywhere_and_blocks_sign_in` |
| Placeholder mismatch → publish rejected | `test_P1_T13_placeholder_mismatch_blocks_publish`, `test_P2_T14_translate_draft_then_publish_…`, `test_P2_T15_email_translation_with_wrong_placeholders_…` |
| `<script>` in a translation → escaped | `test_P1_T13_translated_value_is_escaped_in_templates`, `test_P2_T14_translated_script_is_escaped_on_the_website` |
| Default language/currency cannot be disabled | `test_P1_T13_default_language_and_currency_cannot_be_disabled`, `test_P2_T14_default_language_cannot_be_disabled` |
| Two concurrent default-currency changes → one row, one default | `test_P2_T14_concurrent_default_currency_changes_leave_one_row_with_one_default` (added at this gate; two threads, real commits) |
| Rate ≤ 0 / base = quote rejected; expired rate → no estimate | `test_P1_T13_rates_are_positive_distinct_and_immutable`, `test_P1_T13_money_shows_original_and_estimate_only_with_fresh_rate` |
| Role without localization permission → 403 | `test_P2_T14_roles_without_localization_permissions_get_403` |
| MANUAL kept + flagged outdated, no MACHINE replacement | `test_P2_T16_manual_rows_are_kept_and_flagged_outdated`, `test_P2_T16_changed_pages_…` |
| `auto_publish_machine=false` → DRAFT, not served | `test_P2_T16_machine_rows_are_drafts_and_idempotent` |
| User locale `fr` → French verification email | `test_P2_T15_verification_email_uses_the_recipients_language` |
| Markdown `<script>` / `javascript:` → neither rendered | `test_P2_T15_markdown_cannot_inject_script_or_javascript_links` + `content/markdown.py` self-check |
| E2E: guest → signup → verify → login → revoke other session | `e2e/test_phase2_journey.py::test_P2_E2E_guest_signup_verify_login_and_revoke_other_session` (Playwright; added at this gate, runs in CI) |

## Security review (docs/09 §2 threat model, auth/guest/console flows)
| Control | Status |
|---|---|
| Credential stuffing: throttles, generic errors, Argon2, CAPTCHA on risk | OK (P2-T02, P2-T08) |
| Enumeration: identical reset/signup responses | OK (`ACCOUNT_PREVENT_ENUMERATION`, test above) |
| Google: no silent merge; state/PKCE by allauth | OK (P2-T03) |
| Session: HttpOnly + Secure + SameSite cookies, key rotated at login, CSRF, revoke | OK (`production.py`, Django login, P2-T04) |
| Guest: signed HttpOnly cookie, hashed token, IP-prefix limit, risk score | OK (P2-T05, P2-T08) |
| Console: no `/admin/`, MFA, roles, re-auth, no secret display, no-store | OK (P2-T10; `test_control.py`, `test_website.py`) |
| Translations / pages / emails: escaping, placeholder checks, safe markdown | **Fixed at this gate:** markdown links were limited only by markdown-it's default (blocked javascript:/vbscript:/file:/data:); now only http(s), mailto and site-relative links render (docs/09 §2) |
| Machine translation: only page/email/UI source text is sent | OK (P2-T16; no user data in payloads) |
| Logs: secrets redacted, emails hashed | OK (`core/logging.py`, `test_observability.py`) |
| Headers (docs/09 §4): CSP, Permissions-Policy | **Fixed at this gate:** neither was sent. `SecurityHeadersMiddleware` adds the docs/09 CSP (`CDN_ORIGIN` env adds the CDN) and `Permissions-Policy: camera=(self), microphone=()`. The console font was loaded from Google Fonts (blocked by the CSP) and is now served locally; inline `style=""` attributes were removed. The E2E tests fail on any CSP violation on the visited website and console pages |

## Known issues / follow-ups
- CSP has no `form-action`: Chrome applies it to redirects and it would block the Google sign-in redirect.
- Emails are sent in-request until a provider is chosen (OQ-6).
- P1-T11 staging still waits for OQ-3; the Phase 1 evidence doc and removal of the legacy root/src are still open.

## Evidence
- Migrations: accounts 0001–0008, content 0001, core 0001–0002, localization 0001–0003.
- OpenAPI schema sha256 (prefix): `466a2af51601b070`.
- Tests: 313 passed (pytest), 2 E2E passed (Playwright), 7 vitest; ruff, mypy, import-linter (5 contracts), pip-audit, gitleaks, Trivy in CI.
