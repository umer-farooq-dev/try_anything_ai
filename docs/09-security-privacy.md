# 09 — Security, Privacy & Threat Model

## 1. Data inventory & retention

| Data | Where | Sensitivity | Retention | Deletion |
|---|---|---|---|---|
| Live camera frames, landmarks | Browser memory only | High | Never stored | n/a |
| VTON user photo | `private-uploads` | High (body image) | 24 h default; longer only with PHOTO_REUSE consent (max 30 d) | lifecycle + app delete |
| VTON result | `private-results` | High | 30 d or HISTORY_DAYS if shorter | lifecycle + app delete |
| Email, display name | Postgres | Medium | account life | anonymise on deletion |
| Session meta (IP prefix, UA family) | Postgres | Low | 90 d after revoke | purge task |
| Guest session | Postgres | Low | 90 d after expiry | purge task |
| Consent records | Postgres | Legal | account life + 3 y | anonymised subject |
| Payment events / invoices | Postgres | Financial | as required by tax law (set in Phase 0 legal review) | anonymised user ref |
| Analytics events | Postgres | Pseudonymous | 13 months | partition drop |
| Affiliate clicks | Postgres | Pseudonymous | 25 months | purge task |
| Raw ingestion snapshots | `ingestion-raw` | Business | 30 d | lifecycle |
| Audit events | Postgres | Security | 2 y | archive |
| Application logs | log platform | Must contain no PII | 30 d | platform retention |

Photos are **never** used for model training or shared with third parties except the configured inference
provider (DPA required, provider must not retain > 24 h).

## 2. Threat model (STRIDE per flow)

| Flow | Threat | Control |
|---|---|---|
| Login/signup | Spoofing: credential stuffing | throttles, generic errors, Argon2, optional CAPTCHA on risk |
| Login | Enumeration | identical responses for unknown/known emails; reset always "if exists, sent" |
| Google sign-in | Spoofing/account takeover via email match | verify ID token (iss, aud, exp, nonce, state); no silent merge |
| Session | Hijack/fixation | HttpOnly Secure cookies, rotate on login, CSRF, session revoke |
| Guest | Elevation: bypass limits | server-side counters, IP-prefix limits, risk score, CAPTCHA at threshold |
| Try-on session | Tampering: fake "rendered" to avoid/induce charge | commit only by owner; rate limit; auto-commit after 10 s from start if client silent (policy) |
| VTON upload | Malicious file / polyglot / huge image | signed PUT with content-length-range, magic-byte sniff, decode with Pillow (MAX_IMAGE_PIXELS), ClamAV, re-encode to JPEG, EXIF strip |
| VTON result access | Info disclosure (IDOR) | owner check → 404; 5-min signed URLs; private buckets |
| Affiliate redirect | Open redirect / tampering | signed token, max_age, https + allowlisted domain |
| Webhooks | Spoofing/replay | signature over raw body, timestamp tolerance, unique event_id |
| Control console | Elevation / insider | `/control/` only (Django admin not installed, `/admin/` 404), MFA, roles (§3), re-auth, dual approval, audit, no secret display, no-store responses |
| Translations | Stored XSS via translated strings | values always HTML-escaped, placeholder validation, publish by role only |
| Content pages / emails | XSS or phishing content via markdown | safe markdown renderer (no raw HTML, http(s)/mailto links only), publish by role, audit |
| Machine translation provider | Data leakage | only catalog/page/email source text is sent — never user data, emails, photos; DPA required |
| Country spoofing | Seeing unavailable products | not a security boundary: availability is a UX rule; affiliate redirect re-checks |
| Ingestion | SSRF via source URLs, malicious HTML | domains allowlist per source, no internal IP ranges (block RFC1918/metadata IPs), parse in worker only |
| GPU service | Spoofing/abuse | HMAC signature, private network only, signed URLs scoped per object |
| Asset upload (partner GLB) | Malicious GLB / huge file | size limits, validate with pygltflib in worker, re-export via gltf-transform |
| API | DoS | WAF, throttles, request size 1 MB (JSON), timeouts |
| Supply chain | Malicious dependency | lockfiles, pip-audit/npm audit, Dependabot, SBOM (CycloneDX) |
| Logs | Info disclosure | structlog processors redact keys (password, token, secret, authorization, cookie, email → hash) |

## 3. RBAC matrix (Django groups)

| Capability | Support | Product Admin | Asset Reviewer | Billing Operator | Partner Manager | Super Admin |
|---|---|---|---|---|---|---|
| View users, consents, sessions | ✔ | – | – | ✔ (billing fields) | – | ✔ |
| Revoke user sessions | ✔ | – | – | – | – | ✔ |
| Suspend / reactivate users (Active ⇄ Banned, P2-T13) | ✔ | – | – | – | – | ✔ |
| Brands/categories/products edit | – | ✔ | – | – | – | ✔ |
| Sources: create/run/pause | – | ✔ | – | – | view | ✔ |
| Source policy approve | – | – | – | – | – | ✔ (+reauth) |
| Asset generate | – | ✔ | ✔ | – | – | ✔ |
| Asset approve/reject/publish/rollback | – | – | ✔ | – | – | ✔ |
| Plans/entitlements draft | – | – | – | – | – | ✔ |
| Plan publish | – | – | – | – | – | ✔ (+reauth, preview) |
| Gateways config | – | – | – | – | – | ✔ (+reauth; dual approval deferred while there is one Super Admin, OQ-2) |
| Subscriptions view / reconcile | view | – | – | ✔ | – | ✔ |
| Refund ≤ threshold | – | – | – | ✔ | – | ✔ |
| Refund > threshold | – | – | – | request | – | approve |
| AccessOverride grant | ✔ (≤ 7 d, ≤ 10 units) | – | – | – | – | ✔ |
| Partners, reports, takedown (+reauth; source or whole brand, F10) | – | – | – | – | ✔ | ✔ |
| Languages, translation keys, translations (edit/publish, CSV import/export) | – | ✔ | – | – | – | ✔ |
| Catalog/plan content translations, translation review queue | – | ✔ | – | – | – | ✔ |
| Content pages, email templates (edit/publish) | – | ✔ (INFO pages, emails) | – | – | – | ✔ (+reauth for LEGAL pages) |
| Countries, source shipping countries | – | ✔ | – | – | – | ✔ |
| Currencies and currency rates | – | – | – | ✔ | – | ✔ |
| Default language / default currency | – | – | – | – | – | ✔ (+reauth) |
| Site settings, feature switches | – | – | – | – | – | ✔ (+reauth) |
| Staff accounts: add / edit / delete admins and their roles (`accounts.manage_staff`); no staff sign-up exists; superusers only by superusers; never yourself or the last superuser | – | – | – | – | – | ✔ (+reauth) |
| View VTON photos/results | ✘ never by default | ✘ | ✘ | ✘ | ✘ | ✘ (only with user-granted support ticket consent, audited) |
Implement as permissions `app.action_model` + group seeds (`accounts/roles.py`, synced on every `migrate` by a
`post_migrate` seed because permissions of later apps only exist then). Tests assert the full matrix.
Staff must enrol TOTP and hold an MFA-verified session before any `/control/` page; "+reauth" writes need a
sign-in within 10 minutes (the parked POST is replayed after re-authentication).

## 4. Security headers & config
- CSP (web, single origin — ADR-024): `default-src 'self'; img-src 'self' data: blob: https://cdn.<domain>;
  connect-src 'self' https://cdn.<domain>; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:;
  media-src 'self' blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'` (MediaPipe WASM needs
  `wasm-unsafe-eval`). `style-src 'unsafe-inline'` (Phase 7): the 3D viewer web component (model-viewer) and the
  live try-on set inline styles; a style cannot run code, so scripts stay limited to our own files.
  `connect-src` also lists the origin of `CDN_BASE_URL`, where published GLB models are fetched from, and
  `blob:` (the 3D loader reads a model's embedded textures through blob URLs the page itself creates);
  `img-src` lists the same origin for 2D try-on cut-outs (Phase 9).
  Images also allow any `https:` origin (P4-T02): a product image whose source policy allows showing but not storing
  is loaded from the merchant's CDN. These `<img>` tags carry `referrerpolicy="no-referrer"`; images cannot run
  code, so scripts and connections stay limited to our own origins.
- HSTS 1 year, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`,
  `Permissions-Policy: camera=(self), microphone=()`.
- Django: `SECURE_*` settings on, `SESSION_COOKIE_AGE` 14 d (users), 12 h (staff), `DATA_UPLOAD_MAX_MEMORY_SIZE` 1 MB.
- Infrastructure secrets only via environment injected from secret manager. Business integration credentials
  (e.g. Google sign-in) are entered in the control console, encrypted at rest, write-only, audited (ADR-031).

## 5. Legal/compliance hooks (implemented features, not legal advice)
Consent capture with policy versions; data export & deletion; affiliate disclosure on PDP and legal page;
bot page `/bot` describing crawler and contact for removal; takedown workflow; minors: Terms state 18+ for
photo try-on, and the photo flow asks age confirmation checkbox. Final texts reviewed by counsel (Phase 0/12).
