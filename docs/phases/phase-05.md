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
| P5-T01 | Models: FeatureDefinition (seed keys), Plan, PlanVersion, PlanEntitlement, PlanBrandAccess, PlanCategoryAccess, PlanPrice, Subscription, UsageCounter, UsageLedger, AccessOverride. *Done: `subscriptions` app with every docs/04 §6 model (plan marketing as `tagline` + `bullets` so each is translatable); partial unique index = one ACTIVE Guest and one ACTIVE Free plan; ledger partial unique indexes = one RESERVE and at most one COMMIT/RELEASE per reservation.* |
| P5-T02 | Seed GUEST plan (TRYON_LIVE 3 / ROLLING_24H, TRYON_PHOTO 0), FREE plan (placeholder values), one PAID plan draft — values editable in the control console. *Done: post_migrate seeds feature keys and plans `guest` (TRYON_LIVE 3 / ROLLING_24H, TRYON_PHOTO 0), `free` (placeholder values) published, and `plus` as a draft; never overwrites staff edits.* |
| P5-T03 | `effective_plan_version`, `entitlements.decide`, entitlement cache (Redis, invalidated on subscription/plan change). *Done: `selectors.effective_plan_version` (Guest → GUEST; user → accessible subscription incl. PAST_DUE within SiteSetting grace days, else FREE; `at=` reads published history for previews) and `services.entitlements.decide/summary` (overrides, brand/category access rows incl. category subtrees, COUNT windows NONE / ROLLING_24H / DAILY / MONTHLY / BILLING_CYCLE). Cache: per-subject plan version (5 min), dropped on subscription sync; a generation counter drops all on publish; published entitlements cached by version id.* |
| P5-T04 | `usage.reserve/commit/release` with row locks; stale reservation release task. *Done: `usage.reserve` locks the counter row (`SELECT … FOR UPDATE`), idempotent per subject + key; commit/release share one close key so a reservation closes once; rolling 24 h counts commits from the ledger; Beat `subscriptions.release_stale` every 10 min releases holds older than 30 min.* |
| P5-T05 | Control plans: draft → preview-as-user → publish (re-auth) ; price versions immutable. *Done: Console → Plans and billing → Plans: new paid plan, details (+ translation tab), versions, "New draft" (copy of the live version), draft editor (features/limits/resets, brand and category access), preview as a user email or guest for a date (marks the draft previewed; any edit clears it), publish (Super Admin + re-auth + preview; previous version SUPERSEDED). Prices: added at Stripe first then stored immutable; retire keeps subscribers on theirs.* |
| P5-T06 | `/plans`, `/me/entitlements`, `/guest/entitlements`, `/me/usage`, `/me/dashboard`. *Done: `GET /plans`, `/me/entitlements`, `/guest/entitlements`, `/me/usage`, `/me/dashboard`, `/me/invoices` (cursor) — the Flutter app uses the same endpoints.* |
| P5-T07 | BillingProvider interface + FakeProvider + chosen provider adapter (or ManualRenewalStrategy). *Done: `billing.providers.base.BillingProvider`; `StripeProvider` (official SDK 14, keys from GatewayConfig only; reads periods from subscription items and invoice subscription from `parent` for current API versions) and `FakeProvider` (tests/local). Stripe Billing is recurring, so no ManualRenewalStrategy.* |
| P5-T08 | Checkout, portal, cancel, change endpoints; CheckoutAttempt. *Done: `POST /billing/checkout` (verified email, `Idempotency-Key` UUID → one CheckoutAttempt, trial days from the plan), `/billing/portal`, `/subscription/cancel` and `/change` (re-auth), `/subscription/resume`. After each action the local row is re-read from the provider. The return page shows "confirming…" and polls `/me/entitlements`; no access until the webhook.* |
| P5-T09 | Webhook inbox + processing + provider_updated_at guard + reconciliation task. *Done: `POST /billing/webhooks/{provider}` (signature → `PaymentEvent` unique per provider+event → 200 → `billing.process_payment_event` after commit, retried on provider outage) → fetch subscription/invoice → `subscriptions.services.sync.upsert` with the `provider_updated_at` guard. Beat: `billing.reconcile_provider` nightly 03:15 UTC (also expires day-old checkouts).* |
| P5-T10 | Invoices, refunds with approval threshold, GatewayConfig control screen (secret refs only). *Done: invoices synced from `invoice.*`; refunds from the console invoice page (Billing Operator up to SiteSetting threshold, converted with the current rate — no rate = needs approval; above → Super Admin approves, never the requester). System settings → Payment gateways: the founder's Stripe panel — Active/Inactive, Sandbox/Live, secret key, publishable key, webhook signing secret (write-only, encrypted), webhook address to copy, title, logo (≤ 20 MB, resized), currencies/countries, "Test connection", recent webhook events. Keys must match the mode. Dual approval for gateway changes deferred (one Super Admin).* |
| P5-T11 | Transactional emails via EmailTemplate (recipient language): receipt, payment failed, renewal reminder, cancellation. *Done: EmailTemplates `billing.receipt` (invoice.paid), `billing.payment_failed`, `billing.renewal_reminder` (Beat daily 09:00 UTC, SiteSetting.renewal_reminder_days, once per period), `billing.subscription_canceled` — in the recipient's language, wording edited in Content → Emails.* |
| P5-T13 | PlanTranslation (name, marketing) with control translation tab; pricing page and `/plans` return translated plan text. *Done: `PlanTranslation` (name, tagline, bullets) registered with the translation registry (never auto-published); translation tab on the plan page; `/plans`, the pricing page and the dashboard use the viewer's language.* |
| P5-T12 | Website (Pixio): pricing page, signup wall component, account dashboard/plan/usage/billing/return pages. *Done: `/pricing/` (public plans, features from the live version, prices with "approx." money, trial, gateway title + logo), sign-up wall modal for guests (`ta:signup-wall` event / GUEST_LIMIT_SIGNUP_REQUIRED, SIGNUP_WALL_SHOWN event), account Dashboard (plan, renew/end date, usage bars with reset times), Plan and billing (status, manage at Stripe, cancel with confirm + re-auth, resume, invoices), checkout return page.* |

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
