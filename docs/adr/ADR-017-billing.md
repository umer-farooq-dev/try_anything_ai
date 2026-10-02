# ADR-017: Provider-neutral billing and webhook inbox

- **Status:** ACCEPTED (provider: Stripe, decided 2026-10-02 — OQ-2)
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
The platform sells worldwide; provider availability depends on the legal entity country and target markets, and
providers differ in recurring-billing and currency support.

## Decision
- `billing.providers.base.BillingProvider` interface: `create_checkout`, `create_portal`, `cancel`,
  `change_plan`, `verify_webhook`, `parse_event`, `fetch_subscription`, `fetch_invoice`.
- Implement exactly **one** provider in Phase 5 (chosen at Phase 0 gate). If the provider lacks native
  recurring billing, implement `ManualRenewalStrategy` (invoice + pay-link each period) behind the same interface.
- Webhook inbox: raw body → verify → insert `PaymentEvent(provider,event_id)` unique → 200 → Celery `billing` queue
  processes → fetch latest provider state → update Subscription → rebuild entitlement cache → audit.
- Nightly reconciliation task.
- Open: D-06 provider + entity country.

## Consequences
+ Gateway swappable.

## Alternatives considered
Direct Stripe coupling (rejected).
