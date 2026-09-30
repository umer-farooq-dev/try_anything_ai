# Threat model and operating targets

Design review draft, not a security certification. Trust boundaries: browser to
API; API to database/queue/storage; worker to merchant/provider; staff to admin.

| Abuse case | Required control | Evidence phase |
| --- | --- | --- |
| Account takeover, enumeration, CSRF | Generic auth errors, throttling, CSRF, session revocation, admin MFA | 2 |
| Cross-user photo/job access | Ownership check on every object and signed URL issuance | 2,9 |
| Malicious upload or GLB | Size/type/resource limits, isolated validation, private storage, EXIF stripping | 3,9 |
| SSRF through source/media URL | Approved source domains, block private/reserved IPs and redirect escapes | 3 |
| Open affiliate redirect | Signed opaque token, expiry and HTTPS merchant-domain allowlist | 4 |
| Forged/replayed payment event | Raw-body signature validation, event uniqueness, reconciliation | 5 |
| Quota races/retry double charge | Atomic reserve/commit/release and idempotency | 5,9 |
| Admin privilege escalation | Role matrix, re-auth, immutable audit events | 2 |
| Camera data leakage | On-device processing, no frame/landmark logging or uploads | 0,6 |
| Compromised dependency | Lockfiles, patch review, SCA and build scans | 1,10 |

Review reference: https://owasp.org/www-project-application-security-verification-standard/

## Proposed retention (owner/privacy review pending)

Live frames/landmarks: memory only, stop on navigation/stop/hidden tab. Prototype
report: aggregate timings and model checksum, exported only by tester action;
no images or landmarks. Uploaded original photo: delete after processing, hard
ceiling 24h; unsaved result 24h; optional saved results 30 days. Operational logs
14 days; pseudonymous analytics 30 days; security audit 90 days. Finance records
require country-specific retention approval. Backup expiry/deletion replay must
be documented before production; deletion must prevent restored data resurfacing.

## Event taxonomy draft

product_view, tryon_start, camera_denied, model_load_failed, tryon_end,
favorite_added, affiliate_outbound, checkout_started, payment_confirmed.
Fields: event_id, schema_version, occurred_at, product_id where needed, consented
pseudonymous session, mode, bounded reason code. Exclude raw frames, landmarks,
email, full IP, arbitrary URLs and unbounded free text. Optional analytics require
consent; security/billing events have separate purpose and access rules.

## SLOs and support

Proposed monthly availability 99.5%; catalog p95 <500ms on agreed warm-cache
dataset; live AR/model startup <3s excluding human permission response; sustained
tracking >=24fps, target 30; GLB parse/load <3s with 1-3MB pilot assets. Report
cold/warm separately. These are targets, not measured results. VTON SLO deferred.
Proposed recovery RPO 24h, RTO 4h until funded PITR/restore drill establishes better.

Support owner and contact pending. Sev1: disable affected flow, preserve minimal
audit evidence, investigate/notify owner, restore and verify. Kill switches needed
for source publication, redirects, paid checkout and photo processing. Record
incident timeline and rollback version. No 24/7 support promise until staffed.
