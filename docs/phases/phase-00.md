# Phase 0 — Discovery, permissions & feasibility spikes

| Field | Value |
|---|---|
| Release | R0 |
| Effort | 2–3 weeks |
| Depends on | — |
| Docs to read | 01, 10, 15, ADR-011/013/014/017/021 |

## Goal
Turn unknowns into measured decisions before production code: rights, payments, cloud, 3D quality, dress VTON quality, glasses AR feasibility, cost.

## Out of scope
- Production code in `backend/` or `ui/`. All code lives in `spikes/` and is throwaway.

## Tasks
| ID | Task | Output |
|---|---|---|
| P0-T01 | Source shortlist: 5–10 brands; for each record feed/affiliate availability, robots.txt, terms summary, media rights | `docs/qa/phase-00/sources.md` |
| P0-T02 | Payment evaluation per OQ-2 criteria | `docs/qa/phase-00/payments.md` + ADR-017 update |
| P0-T03 | Cloud/region evaluation (OQ-3) | ADR-022 |
| P0-T04 | **Spike A (3D):** `spikes/asset3d/` — 10 products (5 glasses, 3 watches, 2 bags): rembg → TRELLIS.2 → scale by dimensions → export GLB → view in Three.js on face/wrist | report: auto-usable %, cleanup minutes, GPU seconds |
| P0-T05 | **Spike B (VTON):** `spikes/vton/` — FASHN VTON v1.5 + one commercial API; 20 garments across target markets (western dress, top, shalwar kameez, kurti, lehnga, dupatta, …) × 10 people (consented volunteers) | scoring sheet (garment fidelity, arms, identity, artifacts 1–5), p50/p95 latency, cost/result |
| P0-T06 | **Spike C (glasses AR):** `spikes/glasses-ar/` — FaceLandmarker worker + GLB + head occluder, side-view test | FPS/startup on 20 device/browser combos |
| P0-T07 | Unit-economics sheet using `10` §5 | `docs/qa/phase-00/economics.md` |
| P0-T08 | Threat model review of `09` with founder | sign-off note |
| P0-T09 | Licence registry drafts for TRELLIS.2, FASHN VTON, MediaPipe models | `docs/qa/phase-00/licences.md` |

## Acceptance criteria (Given / When / Then → automated test per line unless marked MANUAL)
- MANUAL: At least one source has approved policy evidence.
- MANUAL: Spike A report shows per-category auto-usable % and average cleanup minutes.
- MANUAL: Spike B report has scores for every garment type, including non-western garments.
- MANUAL: Spike C: glasses stay anchored at ±60° yaw on ≥ 70% of tested combos at ≥ 24 FPS.
- MANUAL: Economics sheet gives a price floor for the Paid plan.

## Exit gate
Founder signs: OQ-1 (ADR-021 ACCEPTED), OQ-2, OQ-3, OQ-4 resolved; at least one legal source; spike reports stored.
