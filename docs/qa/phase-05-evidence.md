# Phase 5 — evidence and gate record

| Field | Value |
|---|---|
| Decision | Automated items PASS; **GO pending** the Stripe sandbox lifecycle run by the founder (MANUAL, below) |
| Reviewed by | Claude Code, 2026-10-02 |
| Provider | Stripe (OQ-2 resolved 2026-10-02), configured in System settings → Payment gateways (ADR-031) |

## Exit gate (phase-05.md)
| Gate item | Result |
|---|---|
| Chosen provider lifecycle passes in sandbox | MANUAL. Steps: (1) Stripe test keys + webhook (address shown on the console page) saved, "Test connection" ✓; (2) publish the Plus draft, add a price; (3) buy with card 4242 4242 4242 4242 → plan becomes Plus after the webhook; (4) Stripe Dashboard → advance the test clock → renewal invoice + receipt email; (5) card 4000 0000 0000 0341 → payment failed → PAST_DUE, then SUSPENDED after the grace days; (6) cancel in the account page → ends at period end → CANCELED, back on Free. Automated equivalent with the FakeProvider: `apps/billing/tests/test_billing.py` |
| Dashboard matches backend | PASS: `test_P5_T12_pricing_dashboard_and_billing_pages` (`/me/dashboard` plan = entitlements plan = subscription) |
| Plan edits need no deploy | PASS: values, prices, access, texts and translations are console data (`test_P5_T05_*`, `test_P5_T05_console_plan_and_payment_pages_for_super_admin`) |

## Acceptance criteria → tests
| Criterion | Test |
|---|---|
| 20 concurrent reserves, limit 3 → exactly 3, ledger balances | `test_P5_T04_twenty_concurrent_reserves_with_limit_three_succeed_exactly_three_times` |
| Reserve then release twice → one RELEASE | `test_P5_T04_guest_at_limit_must_sign_up_and_release_twice_writes_one_entry` |
| Guest at limit → GUEST_LIMIT_SIGNUP_REQUIRED | same test (try-on endpoints call `usage.reserve` in Phase 7) |
| Published version edit → error, new version required | `test_P5_T05_published_version_cannot_be_edited_and_subscribers_keep_their_version` |
| Subscriber stays on v1 when v2 publishes | same test |
| Duplicate webhook → processed once | `test_P5_T09_webhook_activates_once_and_duplicates_are_not_reprocessed` |
| Out-of-order events → provider's latest state | `test_P5_T09_out_of_order_events_end_in_the_providers_latest_state` |
| Checkout return without webhook → no paid access | `test_P5_T08_checkout_return_without_webhook_gives_no_paid_access` |
| Each subscription status → access policy + grace | `test_P5_T03_each_subscription_status_follows_the_access_policy` (8 cases) |
| Preview for a date = actual decision on that date | `test_P5_T05_preview_for_a_date_equals_the_actual_decision_on_that_date` (time-machine) |
| Sandbox lifecycle reconciles | MANUAL (above); nightly reconcile covered by `test_P5_T09_reconcile_repairs_a_missed_webhook` |
