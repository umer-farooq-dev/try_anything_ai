# Phase 5 — Guest/Free/Paid plans, entitlements, usage, billing & dashboard

| Field | Value |
|---|---|
| Release | R1 |
| Effort | 3–4 weeks |
| Depends on | Phase 4, OQ-2 resolved |
| Docs to read | 04 §6–7, 05 §2.8–2.9, 06 (subscription, plan version), 07 F7, 10 §5, ADR-016/017 |

## Goal
All access is decided server-side from versioned admin-configured plans; one payment provider drives subscription state reliably; users see a truthful dashboard.

## Out of scope
- Second payment provider. - Coupons beyond provider-native (optional task P5-T12).

## Tasks
| ID | Task |
|---|---|
| P5-T01 | Models: FeatureDefinition (seed keys), Plan, PlanVersion, PlanEntitlement, PlanBrandAccess, PlanCategoryAccess, PlanPrice, Subscription, UsageCounter, UsageLedger, AccessOverride |
| P5-T02 | Seed GUEST plan (TRYON_LIVE 3 / ROLLING_24H, TRYON_PHOTO 0), FREE plan (placeholder values), one PAID plan draft — values editable in the control console |
| P5-T03 | `effective_plan_version`, `entitlements.decide`, entitlement cache (Redis, invalidated on subscription/plan change) |
| P5-T04 | `usage.reserve/commit/release` with row locks; stale reservation release task |
| P5-T05 | Control plans: draft → preview-as-user → publish (re-auth) ; price versions immutable |
| P5-T06 | `/plans`, `/me/entitlements`, `/guest/entitlements`, `/me/usage`, `/me/dashboard` |
| P5-T07 | BillingProvider interface + FakeProvider + chosen provider adapter (or ManualRenewalStrategy) |
| P5-T08 | Checkout, portal, cancel, change endpoints; CheckoutAttempt |
| P5-T09 | Webhook inbox + processing + provider_updated_at guard + reconciliation task |
| P5-T10 | Invoices, refunds with approval threshold, GatewayConfig control screen (secret refs only) |
| P5-T11 | Transactional emails via EmailTemplate (recipient language): receipt, payment failed, renewal reminder, cancellation |
| P5-T13 | PlanTranslation (name, marketing) with control translation tab; pricing page and `/plans` return translated plan text |
| P5-T12 | Website (Pixio): pricing page, signup wall component, account dashboard/plan/usage/billing/return pages |

## Acceptance criteria (Given / When / Then → automated test per line unless marked MANUAL)
- Given 20 concurrent reserve calls with limit 3, then exactly 3 succeed and ledger balances.
- Given reserve then release twice with same reservation, then one RELEASE entry only.
- Given guest at limit, when starting try-on, then 403 GUEST_LIMIT_SIGNUP_REQUIRED.
- Given plan version published, when editing it, then error; new version required.
- Given subscriber on version 1, when version 2 publishes, then subscriber stays on version 1 until renewal/change policy applies.
- Given duplicate webhook event, then processed once.
- Given out-of-order events (updated then created), then final state equals provider's latest.
- Given checkout return URL without webhook, then no paid access.
- Given each subscription status, then entitlement policy matches `06` + grace days.
- Given preview-as-user for a date, then output equals actual decision on that date (test with time-machine).
- MANUAL: sandbox lifecycle checkout → renewal → failed payment → cancel reconciles.

## Exit gate
Chosen provider lifecycle passes in sandbox; dashboard matches backend; plan edits need no deploy.
