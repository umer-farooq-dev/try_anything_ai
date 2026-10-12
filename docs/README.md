# TryAnything AI — Architecture Pack v1.0

Status: **APPROVED FOR IMPLEMENTATION** (except items marked OPEN)
Owner: Muhammad Ali Shah (founder / product owner)
Based on: Implementation Roadmap v2.0 (30 Sep 2026) + System Blueprint v2 (15 Sep 2026)
Last updated: 12 Oct 2026 (rev 1.3: ADR-023 control console, ADR-024 technical Django templates, ADR-037 original storefront,
ADR-026 whole-site translation, ADR-027 country availability)

Where Roadmap v2.0 (PDF) says Next.js (D-12), PKR/Urdu (D-13) or Django admin, ADR-023/024/025 win.

## Reading order

The numbered Phase 00-13 track is the historical implementation sequence. The current full-launch
truth-reset track is documented in [docs/full-launch/](full-launch/f0-truth-reset.md): read the truth
reset, capability ledger, contract freeze and backlog before starting F1/UI1.

| # | File | Answers | Read when |
|---|---|---|---|
| 01 | `01-system-design.md` | What & why, goals, non-goals, alternatives | Always first |
| 02 | `02-c4-architecture.md` | Boxes & boundaries (C4 context/container/component) | Always |
| 03 | `adr/` | Every locked decision and why | Before touching that area |
| 04 | `04-domain-data-model.md` | Every model, field, constraint, index | Any backend task |
| 05 | `05-api-spec.md` | API conventions + every endpoint | Any API/frontend task |
| 06 | `06-state-machines.md` | Allowed status transitions | Any status change |
| 07 | `07-sequence-flows.md` | Step-by-step runtime flows | Any cross-module feature |
| 08 | `08-frontend-architecture.md` | Routes, modules, try-on engine | Any frontend task |
| 09 | `09-security-privacy.md` | Threat model, RBAC matrix, data retention | Any auth/data task |
| 10 | `10-nfr-slo-capacity-cost.md` | Performance budgets, SLOs, capacity, cost | Perf/infra tasks |
| 11 | `11-infrastructure-deployment.md` | Containers, envs, CI/CD, queues, monitoring | Infra tasks |
| 12 | `12-testing-strategy.md` | What tests, where, how | Every task |
| 13 | `13-coding-standards.md` | Repo layout, layering, naming, patterns | Every task |
| 14 | `phases/phase-00.md` … `phase-12.md` | Task lists + acceptance criteria | Current phase |
| 15 | `15-open-questions.md` | Things not yet decided | Add questions here |

## Glossary

| Term | Meaning |
|---|---|
| Control console | The custom staff admin at `/control/` (Rizz design); replaces Django admin (ADR-023) |
| Website / storefront | The public site: original TryAnything AI Django storefront design (ADR-024 technical boundary, ADR-037 visual design) |
| Subject | The actor that owns usage/results: either a `User` or a `GuestSession` |
| Source | A place product data comes from (`MerchantSource`): brand API, affiliate feed, allowed scrape, manual, partner API |
| Live try-on | Real-time try-on on the device (glasses, watch, earrings, clothes). Never touches the server with frames |
| Garment layer | Transparent front-view picture of a garment + anchor points, made once per variant, approved by a person, warped onto the body live (ADR-032) |
| Photo try-on / VTON / HD photo | Optional: consented photo + garment image → server GPU → generated image (ADR-014) |
| Asset Factory | Pipeline: product image → AI draft GLB → scale → validate → human approve → publish |
| Entitlement | Server decision whether a subject may use a feature/brand/category/mode, and how much |
| Reservation | Temporary hold on 1 usage unit; later COMMIT (consumed) or RELEASE (refunded) |
| Plan version | Immutable snapshot of a plan's entitlements; subscriptions point to a version |
| D-xx | Decision from roadmap v2 decision register; each maps to an ADR |
