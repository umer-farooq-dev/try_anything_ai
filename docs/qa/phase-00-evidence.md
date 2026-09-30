# Phase 0 — evidence and gate record

| Field | Value |
|---|---|
| Decision | **CONDITIONAL GO** to start Phase 1 in parallel with Phase 0 |
| Decided by | Founder (Muhammad Ali Shah), 2026-09-30 (in chat with Claude Code) |
| Phase 0 gate | NOT passed — remains open until the items below are done |

## Architecture decisions recorded on 2026-09-30
ADR-023 custom Rizz control console (no Django admin) · ADR-024 Pixio Django-template website (no Next.js) ·
ADR-025 global admin-managed languages/currencies, English/USD default, Django i18n engine + DB text ·
ADR-026 whole-site translation · ADR-027 country availability. Founder rule: nothing business-related is
hardcoded; everything is controlled from the control console.

## Conditions
- Phase 1 work that does not depend on open Phase 0 items proceeds now.
- P1-T11 (staging deploy) waits for OQ-3 (cloud provider).
- Phase 5 waits for OQ-2; Phases 6/8 wait for OQ-1 (ADR-021) and the spikes; Phase 8 waits for OQ-4.

## Phase 0 items still open (owner: founder unless noted)
| ID | Item | Status |
|---|---|---|
| P0-T01 / OQ-7 | Source shortlist + policy evidence | OPEN |
| P0-T02 / OQ-2 | Payment provider & entity | OPEN |
| P0-T03 / OQ-3 | Cloud provider & region (ADR-022) | OPEN |
| P0-T04 | Spike A — 3D | OPEN (engineering, when scheduled) |
| P0-T05 / OQ-4 | Spike B — VTON | OPEN (engineering, when scheduled) |
| P0-T06 | Spike C — glasses AR (Codex prototype `prototypes/phase0-ar` exists; not measured) | OPEN |
| P0-T07 | Unit economics | OPEN |
| P0-T08 | Threat model review | OPEN |
| P0-T09 | Licence registry | OPEN |
| OQ-1 | Pilot category order | OPEN |
| OQ-5, OQ-6, OQ-11 | CAPTCHA, email provider, translation provider | OPEN |
