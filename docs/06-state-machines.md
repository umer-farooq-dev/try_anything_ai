# 06 — State Machines

Every status change goes through `<app>/state.py` → `transition(obj, to, *, actor, reason)` which checks the table
below, writes `AuditEvent`, and raises `InvalidStateTransition` (→ 400 `INVALID_STATE_TRANSITION`) otherwise.
Transitions not listed are forbidden. Implement with a small in-house helper (`core.state.StateMachine`), not a library.

## Product
```mermaid
stateDiagram-v2
  [*] --> IMPORTED
  IMPORTED --> VALIDATED: schema+required fields ok
  IMPORTED --> REVIEW: validation issues
  VALIDATED --> PUBLISHED: quality>=threshold AND policy ok AND brand ACTIVE (auto)
  VALIDATED --> REVIEW: quality<threshold
  REVIEW --> PUBLISHED: staff approve
  REVIEW --> ARCHIVED: staff reject
  PUBLISHED --> STALE: all offers stale/out of source
  STALE --> PUBLISHED: fresh offer again
  PUBLISHED --> ARCHIVED: source removed / takedown / staff
  STALE --> ARCHIVED: stale > 14 days
  ARCHIVED --> REVIEW: staff restore
```
Public API shows only PUBLISHED (and STALE never).

## Asset version (single unified machine — D-08)
```mermaid
stateDiagram-v2
  [*] --> DRAFT: generated/uploaded
  DRAFT --> AUTO_VALIDATED: all validators pass
  DRAFT --> REJECTED: validators fail
  AUTO_VALIDATED --> HUMAN_APPROVED: reviewer APPROVE
  AUTO_VALIDATED --> REJECTED: reviewer REJECT
  HUMAN_APPROVED --> PUBLISHED: publish (becomes active_version)
  PUBLISHED --> RETIRED: newer version published or rollback away
  RETIRED --> PUBLISHED: rollback to this version
```
TryOnAsset.status derived: no versions → MISSING; job running → GENERATING; any AUTO_VALIDATED/HUMAN_APPROVED
without active → IN_REVIEW; active_version set → LIVE; last job failed and no active → FAILED.
Only `HUMAN_APPROVED → PUBLISHED` may set `active_version`. `origin=PARTNER_CAD|ARTIST` still needs reviewer approval.

## Asset generation job
`QUEUED → BG_REMOVAL → GENERATING → SCALING → VALIDATING → DONE`; any non-terminal → `FAILED` (error_code).
Retry creates a **new** job (attempt+1, max 3 per product per day).

## VTON upload
`PENDING_UPLOAD → UPLOADED → VALIDATED | REJECTED`; any → `DELETED`. `expires_at` reached → DELETED by task.

## VTON job
```mermaid
stateDiagram-v2
  [*] --> QUEUED
  QUEUED --> RUNNING
  QUEUED --> CANCELED
  RUNNING --> POSTPROCESSING
  RUNNING --> FAILED
  RUNNING --> QUEUED: retryable error, attempts<3
  RUNNING --> CANCELED
  POSTPROCESSING --> SUCCEEDED
  POSTPROCESSING --> FAILED
  SUCCEEDED --> EXPIRED: result expires/deleted
```
Usage: RESERVE at create; COMMIT at SUCCEEDED; RELEASE at FAILED (technical codes MODEL_ERROR, TIMEOUT,
PROVIDER_DOWN) or CANCELED. FAILED with INVALID_INPUT/UNSUPPORTED_POSE/POLICY also RELEASE (user not charged
for unusable input) — policy may change via ADR.

## Live try-on session
`STARTED → RENDERED → COMPLETED | ABANDONED`; `STARTED → FAILED | ABANDONED`.
STARTED holds a reservation; RENDERED commits; FAILED/ABANDONED before RENDERED releases; sessions STARTED > 30 min
auto-ABANDONED.

## Subscription (local)
```mermaid
stateDiagram-v2
  [*] --> INCOMPLETE: checkout created
  INCOMPLETE --> TRIALING
  INCOMPLETE --> ACTIVE: payment confirmed
  INCOMPLETE --> CANCELED: expired
  TRIALING --> ACTIVE
  TRIALING --> CANCELED
  ACTIVE --> PAST_DUE: payment failed
  PAST_DUE --> ACTIVE: paid
  PAST_DUE --> SUSPENDED: grace over
  SUSPENDED --> ACTIVE: paid
  SUSPENDED --> CANCELED
  ACTIVE --> CANCEL_AT_PERIOD_END: user cancels
  CANCEL_AT_PERIOD_END --> ACTIVE: resumed
  CANCEL_AT_PERIOD_END --> CANCELED: period end
```
Transitions are driven **only** by verified provider state (webhook processing or reconciliation). Out-of-order
events ignored if `provider_updated_at` older than stored.

## Merchant source
`PROPOSED → POLICY_REVIEW → ACTIVE`; `ACTIVE ↔ PAUSED` (auto or staff); `ACTIVE|PAUSED → DISABLED`;
any → `TAKEN_DOWN` (hides all products of that source within 1 h); `ACTIVE → DISABLED` when `migrated_to` set.

## Plan version
`DRAFT → PUBLISHED → SUPERSEDED` (when a newer version publishes). Publishing requires Super Admin + re-auth +
preview viewed. PUBLISHED is immutable.

## Data request
`REQUESTED → VERIFIED (re-auth/email link) → PROCESSING → COMPLETED`; `REQUESTED → REJECTED`.
Deletion order: cancel active subscription at provider → delete uploads/results → anonymise user (email →
`deleted+<public_id>@invalid`, names blank) → keep invoices (legal) and ledger with anonymised reference.

## Brand partner
`PROSPECT → NEGOTIATING → ACTIVE → PAUSED ↔ ACTIVE → ENDED`.
