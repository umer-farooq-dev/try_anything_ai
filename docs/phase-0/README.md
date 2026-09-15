# Phase 0 discovery pack

UPDATE 2026-09-16: [Revision 2](revision-2.md) supersedes the scope and gates below.
Use supplied Rizz/Pixio Django templates, custom admin, configurable languages
(English default) and currencies (USD default). Business decisions are deferred
from development gates by owner instruction.

Date: 2026-09-16. Status: IN PROGRESS; exit gate NOT PASSED.

Source: `TryAnything_AI_Phased_Implementation_Roadmap.pdf`, page 7; original
blueprint pages 4-11 and 18-25. The detailed roadmap governs phase numbering.
Existing foundation repair is reusable Phase 1 groundwork, not Phase 0 sign-off.

## Pilot scope

Owner-confirmed launch markets: Pakistan (PK), India (IN), USA (US), UK (GB),
Brazil (BR), with future country expansion. This supersedes the roadmap's
single-market proposal. Country/locale/currency/merchant eligibility must be
configuration, not hardcoded application branches. Each market needs its own
catalog rights, currency, payment and privacy readiness checks before enablement.

Website/PWA, admin and DRF APIs now; mobile implementation later. Proposed first
slice: glasses, 30-50 products, 2-3 approved merchants, Free plus one Paid plan.
Watches follow the glasses device gate. Visual preview does not promise physical
fit or exact material/color. Checkout occurs on the merchant website.

## Deliverables

- [Architecture decisions](architecture.md): frontend, auth, storage, region, payment and API.
- [API draft](api-draft.yaml): resource/error shapes; design only.
- [Governance](governance.md): rights, gateway eligibility and component licensing records.
- [Security and operations](security-operations.md): threats, retention, events, SLOs and support.
- [Feasibility protocol](feasibility.md): camera/landmark/GLB lab and 20-device evidence.
- [Gate record](gate.md): approvals and remaining evidence.
- Prototype: `prototypes/phase0-ar/`, independent of production Django routes.

## Decisions needing product owner input

Legal business country; merchant names and written permissions in each market;
payment/payout route; hosting region/budget; Free/Paid usage limits; retention and
saved-result policy. None is silently approved by a suggested technical default.

## Working agreement

Implement one phase, test, review evidence, record GO/CONDITIONAL GO/NO-GO, then
advance. Local commits after work; no push unless explicitly requested. Pending
rights, payment approval or physical-device results cannot be replaced by unit tests.
