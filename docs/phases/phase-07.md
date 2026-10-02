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
- ~~Hand/wrist tracking (Phase 9)~~ — built now with the shared foundation (founder 2026-10-02, ADR-021). - Photo capture upload (never for live).

## Tasks
| ID | Task |
|---|---|
| P7-T01 | `tryon/core`: camera, frame pump, worker bridge, capability tiers. *Done: `static/storefront/js/tryon/live.js` — capability tiers (WebGL2, camera, workers, memory/cores → LOW/MID/HIGH), camera with the 1280→960→640 ladder, frame pump (`requestVideoFrameCallback`, one ImageBitmap in flight, transferred to the worker).* |
| P7-T02 | Vision worker with FaceLandmarker (`outputFacialTransformationMatrixes: true`, GPU delegate, CPU fallback), models self-hosted on CDN. *Done: `vision.worker.js` (module worker) with FaceLandmarker (`outputFacialTransformationMatrixes`) and HandLandmarker (watch, bracelet, ring — founder: all categories together), GPU delegate with CPU fallback; tasks-vision 1.0.1, its wasm and both models (hash-pinned) are served from our static files (`ui/build-vendors.mjs`).* |
| P7-T03 | Three.js scene matched to video FOV; GLB cache; env lighting; lens transparent material handling. *Done: `scene.js` — three.js 0.183.2 camera at the console's field of view and the video's aspect, GLB cache per URL, RoomEnvironment lighting, model pivot per kind (front/top/centre).* |
| P7-T04 | Head occluder HEAD_V1 (depth-only canonical head mesh) + tuning. *Done: HEAD_V1 depth-only ellipsoid parented to the head pose, HAND_V1 elliptic cylinder at the wrist/finger; sizes and centre are console settings.* |
| P7-T05 | Glasses plugin `computeTransform` + One-Euro smoothing + confidence hide/recover. *Done: `plugins.js` (pure maths): glasses at the nose bridge, earrings as a mirrored pair, necklace at the neck base, watch/bracelet on the wrist, ring on the ring finger (hand distance from its metric size in the picture); One-Euro smoothing (`smoothing.js`, quaternion sign-continuous); hide below the confidence threshold and reset filters on recovery.* |
| P7-T06 | Live mirror UI: permission gate, consent sheet, guidance overlay (face centered, distance, light, remove own glasses), swatch bar with material swap, same-category carousel, local snapshot. *Done: `/p/<slug>/try/` (Pixio): start card with privacy lines, CAMERA_LIVE consent sheet, guidance (light, look at camera, closer/back, centre, show wrist) from translation keys, colour swatches (material swap, no download), same-category carousel, switch camera, local snapshot (never uploaded), signup wall / plan limit messages; PDP shows "Try on live" for LIVE_3D products.* |
| P7-T07 | Backend: `POST /tryon/sessions`, `/rendered`, `/end` with reserve/commit/release; auto-abandon task. *Done: `apps/tryon`: `POST /tryon/sessions` (Idempotency-Key; consent + entitlement + TRYON_LIVE reserve), `/rendered` (commit exactly once — conditional update), `/end` (release before render); Beat task `tryon.abandon_stale` every 5 min with the console's minutes; guest sessions move to the user on sign-up.* |
| P7-T08 | tryon-config endpoint completion (LOD by device, materials, disclaimer). *Done: tryon-config adds `glb_urls` (low/high), `tracker` (face/hand), `tracker_model_url` and `live` (every console tuning value) for web and the Flutter app.* |
| P7-T09 | Telemetry: startup_ms, fps, confidence, failure_reason → events. *Done: TRYON_CTA_CLICK, PERMISSION_GRANTED/DENIED, TRYON_RENDERED (startup_ms), TRYON_QUALITY every 10 s (fps, confidence), TRYON_COLOR_SWITCH; sessions keep startup_ms, avg_fps and failure_reason → console 3D assets → Live try-on report (start/render/complete rates per kind, failures, devices).* |
| P7-T10 | Adaptive quality ladder (`08` §5.3); fallbacks (no WebGL2 → VIEWER_360/gallery). *Done: fps below the console floor for N seconds → lower camera resolution → low LOD → "not fully supported" hint; no WebGL2/camera/worker or a tracker load failure → the 360° viewer (if a model exists) or back to the product.* |
| P7-T11 | Control: per-device QA checklist page, alignment complaint link (asset version + device class, no images). *Done: Device QA page per live version (six checks, measured FPS, signed by the staff user) and shopper "Doesn't look right?" reports (`POST /tryon/alignment-reports`: version + device class + reason, no image) listed with Resolve.* |
| P7-T12 | Network privacy test: Playwright intercept asserts no request bodies contain image/landmark data. *Done: `e2e/test_phase7_live.py` — Chromium with a fake camera runs a full session (tracker really loads in the browser); every request body ≤ 2 KB except events, no image/video/multipart, no landmark/matrix text, no CSP violation.* |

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
