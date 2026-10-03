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
| P9-T01 | HandLandmarker in vision worker; wrist frame from landmarks 0,5,17 (+ world landmarks). *Done in Phase 7: HandLandmarker in the vision worker; wrist frame from landmarks 0, 5, 9, 17 and world landmarks; distance from the hand's metric size.* |
| P9-T02 | Watch plugin: anchor WRIST_CENTER, scale by wrist width vs STRAP_WIDTH_MM/CASE_DIAMETER_MM, forearm direction, HAND_V1 occluder, left/right handedness. *Done: WRIST_CENTER plugin at real size from CASE_DIAMETER_MM (or the kind's default size), forearm direction, HAND_V1 occluder, handedness; tests: case centre within 3 mm, mirrored left hand faces the same way.* |
| P9-T03 | Earrings plugin (LIVE_2D sprite or light GLB) anchored to earlobe landmarks with yaw-based visibility. *Done: earrings as a mirrored pair (3D model or LIVE_2D cut-out), the earring on the ear turned away hidden past a console-set head turn (default 30°).* |
| P9-T04 | Asset Factory watch template (generated case + template strap) and earrings 2D cutout path. *2D cut-out path done for every wearable (founder 2026-10-03, no GPU): background removal → trim → real size from the measurement → checks (opens, background removed, resolution, bytes, size, anchor) → SPRITE version, published automatically when the checks pass (switch in 3D settings). The watch template strap for 3D models is deferred with the GPU work (docs/qa/pending-manual.md).* |
| P9-T05 | Category calibration schemas + QA rubrics per kind in the control console. *Done: per kind in 3D settings: try-on mode (LIVE_2D / LIVE_3D / VIEWER_360), start position and rotation for new versions, size rule; the device QA checklist applies to every kind.* |
| P9-T06 | Flags `live_tryon_watch`, `live_tryon_earrings`; independent rollback per category. *Done: per-kind "Live try-on on" switch (3D settings → kind rules) instead of waffle flags: off hides 2D try-on and sends 3D models to the 360° viewer for that kind only; other kinds are unaffected.* |

## Acceptance criteria (Given / When / Then → automated test per line unless marked MANUAL)
- Unit: watch transform aligns case center within 3 mm on synthetic hand pose; handedness mirrored correctly.
- Given watch flag off, then watch products return mode VIEWER_360 or NONE and glasses unaffected.
- Given low-tier device, then low LOD or 2D fallback selected.
- Code check: no changes to accounts/catalog/subscriptions apps in this phase's diff (except enum additions via ADR).
- MANUAL: slow wrist rotation stays aligned across skin tones, lighting, both hands.

## Exit gate
Watch passes device/quality gate; third category addable via plugin only.
