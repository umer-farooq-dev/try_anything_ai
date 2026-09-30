# Phase 7 — Glasses live AR (3D with side view)

| Field | Value |
|---|---|
| Release | R1 |
| Effort | 4–5 weeks |
| Depends on | Phase 5, Phase 6 |
| Docs to read | 05 §2.6, 06 (session), 07 F2, 08 §4–5, 10 §1/§3, ADR-012/018 |

## Goal
Glasses render in real time on the user's face with correct scale, natural side view via head occlusion, live color switching, and zero frame upload.

## Out of scope
- Hand/wrist tracking (Phase 9). - Photo capture upload (never for live).

## Tasks
| ID | Task |
|---|---|
| P7-T01 | `tryon/core`: camera, frame pump, worker bridge, capability tiers |
| P7-T02 | Vision worker with FaceLandmarker (`outputFacialTransformationMatrixes: true`, GPU delegate, CPU fallback), models self-hosted on CDN |
| P7-T03 | Three.js scene matched to video FOV; GLB cache; env lighting; lens transparent material handling |
| P7-T04 | Head occluder HEAD_V1 (depth-only canonical head mesh) + tuning |
| P7-T05 | Glasses plugin `computeTransform` + One-Euro smoothing + confidence hide/recover |
| P7-T06 | Live mirror UI: permission gate, consent sheet, guidance overlay (face centered, distance, light, remove own glasses), swatch bar with material swap, same-category carousel, local snapshot |
| P7-T07 | Backend: `POST /tryon/sessions`, `/rendered`, `/end` with reserve/commit/release; auto-abandon task |
| P7-T08 | tryon-config endpoint completion (LOD by device, materials, disclaimer) |
| P7-T09 | Telemetry: startup_ms, fps, confidence, failure_reason → events |
| P7-T10 | Adaptive quality ladder (`08` §5.3); fallbacks (no WebGL2 → VIEWER_360/gallery) |
| P7-T11 | Control: per-device QA checklist page, alignment complaint link (asset version + device class, no images) |
| P7-T12 | Network privacy test: Playwright intercept asserts no request bodies contain image/landmark data |

## Acceptance criteria (Given / When / Then → automated test per line unless marked MANUAL)
- Unit: glasses transform with synthetic matrix places bridge anchor within 2 mm of expected position.
- Unit: One-Euro filter reduces jitter variance ≥ 60% on recorded landmark sequence without > 100 ms lag.
- Given permission denied, then session FAILED PERMISSION_DENIED and reservation released.
- Given first stable render, then COMMIT exactly once even if `/rendered` sent twice.
- Given color swatch tap, then no GLB re-download (cache) and material change < 300 ms (perf mark).
- Playwright: during full session no request payload > 2 KB except events; no `image/*` uploads.
- MANUAL: device matrix — ±60° yaw anchored, temples hidden behind head, ≥ 24 FPS, startup < 3 s.

## Exit gate
Signed device matrix + asset QA pass; no privacy leak; dashboards show start/render/complete rates.
