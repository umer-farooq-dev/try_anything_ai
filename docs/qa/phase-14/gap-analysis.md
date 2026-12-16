# Phase 14 — audit and gap analysis (live 3D garment engine)

Date: 2026-12-16. This was written by reading the code at master `3b2341f` and testing on the live server.
It is the input to ADR-038 and `docs/phases/phase-14.md`.

## 1. What exists and is reused

| Component | File | State | Reuse |
|---|---|---|---|
| Vision worker (MediaPipe in a module worker, GPU→CPU fallback) | `tryon/vision.worker.js` | Works for face, hand and pose | Extend: pose Full, world landmarks, segmenter |
| One-Euro filter, PoseFilter | `tryon/smoothing.js` | Works (glasses) | Reuse as is |
| Capability detection, FrameScheduler, FpsWindow | `tryon/runtime.js` | Works | Reuse; add a thermal/FPS-based tier switch |
| Body guide rules and voice guide | `tryon/bodyGuide.js`, `photo.js` | Works (photo try-on) | Reuse the rules and the speech helper |
| three.js r183 scene, GLTFLoader, PBR, environment | `tryon/scene.js` | Works (glasses, LIVE_3D) | Reuse the renderer setup |
| Consent sheet (CAMERA_LIVE) | `consent.js` | Works; policy published 2026-12-16 | Reuse |
| Live session API and quotas | `/api/v1/tryon/sessions` | Works | Reuse |
| GLB upload, review queue and publish (HUMAN_APPROVED) | `apps/assets` | Works | Reuse for templates |
| 2D garment engine (ADR-032) | `tryon/dress.js`, `garment.js`, `garment_engine.js` | Prototype, staff only | Keep as the fallback |
| Product, variant and colour swatches | `apps/catalog` | Works | Reuse for the white, black and printed variants |
| Feature flags | — | None found | **Gap** |

## 2. Limits of the current 2D engine (why it cannot meet Milestone 1)
- **Geometry:**
  - The torso is a bilinear quad between the shoulders and hips, so it has no depth and no rotation.
  - Sleeves are rigid affine pieces that do not bend at the elbow.
- **Occlusion:** the arms are pasted back as shoulder–elbow–wrist triangles of camera pixels, with no hands and no segmentation. A hand crossing the chest is cut wrongly.
- **Print:** the print is stretched by the quad, so it shears when the shoulders tilt and slides as the hip points jitter.
- **Smoothing:** only 7 landmarks are smoothed, and all smoothing resets whenever tracking drops.
- **Rendering:**
  - Canvas 2D at `globalAlpha` opacity, with no lighting or shading.
  - The canvas is re-sized every frame (`canvas.width = …`), which reallocates the buffer per frame.
  - Inference and drawing share one `requestAnimationFrame` loop (`send()` inside `draw()`).
- **Missing features:** confidence-based recovery, a framing voice guide, capture, and measurements of any kind.

## 3. Camera mapping, mirroring and aspect (checked)
- **Glasses (`live.js` / `scene.js`):**
  - The video and the WebGL canvas share the same CSS `scaleX(-1)` and `object-fit: cover`.
  - The canvas buffer follows the camera resolution (640×480 seen on the founder's laptop after the rung drop).
  - Placement on the eyes was correct when the head was still. Lag shows only while moving.
  - **OK to reuse.**
- **2D dress (`dress.js`):** mirrors inside the canvas with `setTransform(-1,0,0,1,w,0)` and mirrors the landmarks with `1-x`. This is consistent, but it differs from the glasses approach. The new engine follows the glasses approach: raw frames to the worker, CSS mirror.
- **Risk:**
  - `object-fit: cover` crops the frame on portrait phones.
  - The landmark → screen projection must use the same crop.
  - The new engine projects in camera space and lets the canvas share the video's CSS box, so both crop identically.

## 4. Performance bottlenecks found
- One frame in flight (good). There is no separate render loop for the 2D engine.
- `createImageBitmap(video)` runs per inference at full camera resolution. A downscaled bitmap would be cheaper.
- There is no inference-rate control per task. Pose and the segmenter need different rates (15–30 and 8–15 Hz).
- The device tier is guessed from `deviceMemory` and `hardwareConcurrency` (Safari reports neither), so iPhones fall back to defaults. The tier must be measured from real FPS.

## 5. Licences (dependencies and weights used or planned)

| Item | Licence | Commercial use |
|---|---|---|
| three.js r183 | MIT | Yes |
| @mediapipe/tasks-vision 1.0.1 + WASM | Apache-2.0 | Yes |
| Pose Landmarker Lite / Full | Apache-2.0 (Google model cards) | Yes |
| Selfie Multiclass 256×256 | Apache-2.0 (model card) | Yes; to be vendored with its card |
| model-viewer | Apache-2.0 | Yes |
| rembg (MIT) + U²-Net (Apache-2.0) | — | Yes |
| TRELLIS image-large | MIT | Yes (GPU service, optional) |
| Blender | GPL-3.0 (the tool only) | Our generated assets are our own; the GPL does not apply to output data |
| FASHN VTON 1.5 code and weights | Apache-2.0 | Yes, **but** the default `fashn-human-parser` inherits the NVIDIA SegFormer research licence → **not commercial** (founder confirmed). Blocked (OQ-16) |
| Gemini image API | Google API terms | Optional provider only, off unless the founder enables it |

## 6. Gaps for Milestone 1 (men's T-shirt)

| # | Gap | Phase-14 task |
|---|---|---|
| G1 | No rigged T-shirt asset | P14-T02 Blender Python generator (original) |
| G2 | No print / logo test texture | P14-T02 three variants: white, black, our own printed graphic |
| G3 | No skeleton retargeting from pose | P14-T04 |
| G4 | No segmentation | P14-T05 |
| G5 | No separate render and inference loops | P14-T06 |
| G6 | No garment template data or console | P14-T03 |
| G7 | No feature flags | P14-T01 |
| G8 | No capture to device | P14-T08 |
| G9 | No real performance measurement report | P14-T09 |
| G10 | Device tier not measured | P14-T06 |
| G11 | Test brand "TryAnything Originals" missing | P14-T03 (seeded via the console flow) |

## 7. Known risks (to be checked by testing, not assumed)
- The segmenter at 256×256 with full body at ~2 m may give poor hand masks. A hand-region pass may be needed.
- MediaPipe depth (`z`) is noisy, so torso rotation is estimated from the shoulder and hip width ratio and the world landmarks, and gated by confidence.
- iPhone Safari: no `deviceMemory`, the worker GPU delegate is often unavailable, and the CPU path is slower.
- A Blender-generated T-shirt will look simpler than an artist asset. It is treated as a prototype until visually validated.
