# ADR-016: Versioned plans, server-side entitlements, atomic usage

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
No hardcoded commercial values; web and Flutter must get identical decisions; no quota overspend.

## Decision
- `Plan` → `PlanVersion` (immutable once published) → `PlanEntitlement`, `PlanBrandAccess`, `PlanCategoryAccess`.
- Subjects: User (via active Subscription or Free plan) or GuestSession (Guest plan).
- `entitlements.decide(subject, feature, *, brand=None, category=None, mode=None) -> Decision`.
- `usage.reserve(...)` uses `SELECT ... FOR UPDATE` on `UsageCounter`; `commit` / `release` by `reservation_id`,
  ledger entries immutable with unique idempotency keys.
- Live try-on reserves on session start and commits when the first stable render is reported (or 10 s);
  releases if camera permission denied or engine fails before render. VTON commits on result delivered.
- Unlimited represented as `{"unlimited": true}`, never a large number.

## Consequences
+ Auditable, explainable access.

## Alternatives considered
Counters in Redis only (rejected: durability).
