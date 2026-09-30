# Phase 9 — Watch & accessory AR

| Field | Value |
|---|---|
| Release | R2 |
| Effort | 3–4 weeks |
| Depends on | Phase 7 |
| Docs to read | 08 §5, ADR-012/013 |

## Goal
Prove the try-on platform is extensible with watch (and earrings) without touching core account/catalog/entitlement code.

## Out of scope
- Rings, shoes live AR (beta later).

## Tasks
| ID | Task |
|---|---|
| P9-T01 | HandLandmarker in vision worker; wrist frame from landmarks 0,5,17 (+ world landmarks) |
| P9-T02 | Watch plugin: anchor WRIST_CENTER, scale by wrist width vs STRAP_WIDTH_MM/CASE_DIAMETER_MM, forearm direction, HAND_V1 occluder, left/right handedness |
| P9-T03 | Earrings plugin (LIVE_2D sprite or light GLB) anchored to earlobe landmarks with yaw-based visibility |
| P9-T04 | Asset Factory watch template (generated case + template strap) and earrings 2D cutout path |
| P9-T05 | Category calibration schemas + QA rubrics per kind in the control console |
| P9-T06 | Flags `live_tryon_watch`, `live_tryon_earrings`; independent rollback per category |

## Acceptance criteria (Given / When / Then → automated test per line unless marked MANUAL)
- Unit: watch transform aligns case center within 3 mm on synthetic hand pose; handedness mirrored correctly.
- Given watch flag off, then watch products return mode VIEWER_360 or NONE and glasses unaffected.
- Given low-tier device, then low LOD or 2D fallback selected.
- Code check: no changes to accounts/catalog/subscriptions apps in this phase's diff (except enum additions via ADR).
- MANUAL: slow wrist rotation stays aligned across skin tones, lighting, both hands.

## Exit gate
Watch passes device/quality gate; third category addable via plugin only.
