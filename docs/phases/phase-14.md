# Phase 14 — Live 3D garment engine, Milestone 1: men's T-shirt (ADR-038)

## Goal
One professionally working live try-on of a men's T-shirt on our own test brand "TryAnything Originals". The customer flow is:
1. Open the brand.
2. Pick a T-shirt and press **Try On**.
3. Start the camera and get positioning guidance.
4. See the T-shirt aligned with the body while moving the arms and turning left and right.
5. Switch between the white, black and printed variants.
6. Capture a preview to the device.

Glasses and jewellery stay unchanged. The 2D dress engine (ADR-032) stays as the fallback. Everything new is behind feature flags that are off by default.

## Out of scope (after Milestone 1)
- Advanced multi-tenant management, Shopify and WooCommerce, the embeddable widget and SDK.
- AI size recommendation and advanced cloth simulation.
- Other garment categories and paid GPU photo generation.

The engine is still built as a standalone module so it can be embedded later.

## Tasks

| ID | Task |
|---|---|
| P14-T01 | **Feature flags.** Console → Advanced → Live garment settings (singleton, audited):<br>• `garment3d_enabled` (off)<br>• `segmentation_enabled`<br>• `pose_model` (AUTO/LITE/FULL)<br>• target rates: render, pose, segmentation<br>• smoothing<br>• confidence thresholds<br>• lighting strength<br>• shadow strength |
| P14-T02 | **Original T-shirt asset (Blender Python, `tools/blender/tshirt.py`).** Generates:<br>• a T-shirt mesh with proper topology, neck opening and sleeves<br>• UVs (front, back, sleeves)<br>• a humanoid upper-body armature with skin weights<br>• morph targets (shoulders, chest, waist, torso length, sleeve length)<br>• GLB export<br>Three textures: white, black, and printed with our own original graphic.<br>Every file is added to the asset licence registry. Status: prototype until visually validated. |
| P14-T03 | **Garment template data.** A template holds:<br>• category, base GLB and version<br>• bone map and morph spec<br>• anchors, calibration and dimensions<br>A product variant points to a template plus its textures (base colour, normal, roughness).<br>Console: upload, review, calibrate.<br>Seed the brand "TryAnything Originals" and its 3 variants through the console flow.<br>`docs/04` is updated first. |
| P14-T04 | **Retargeting.**<br>• Pose world landmarks → shoulder, upper-arm, forearm, spine and chest bone rotations.<br>• Torso yaw from the shoulder/hip width ratio and world z.<br>• Scale and position from the 2D shoulder and hip span and the camera FOV.<br>• Morph weights from visual proportions only.<br>• One-Euro smoothing, confidence gating, tracking-loss hold and fade, recovery. |
| P14-T05 | **Segmentation occlusion.** Selfie Multiclass in the worker at 8–15 Hz. Skin, face and hair masks are composited over the garment; pose depth order decides which arm is in front. Visible arms are never hidden. |
| P14-T06 | **Performance.**<br>• Separate render and inference loops, with pose interpolation.<br>• Downscaled inference bitmaps and adaptive resolution.<br>• Device tier measured from real FPS and thermal drops; Lite↔Full switch.<br>• Buffer and material reuse, lazy loading, dispose on stop.<br>• Main-thread or CPU fallback, and a 2D fallback for low-end devices. |
| P14-T07 | **Live page.**<br>• `/p/<slug>/try/` uses the 3D engine for products whose category template is published and the flag is on.<br>• Consent and session API reused.<br>• Framing guidance with the existing voice guide.<br>• Colour switching without reloading the camera. |
| P14-T08 | **Capture.**<br>• Camera frame + rendered garment composed off-screen at the camera resolution, with correct orientation and no UI.<br>• Download, or Web Share initiated by the customer.<br>• No upload, no storage, nothing in analytics.<br>• Camera released on stop. |
| P14-T09 | **Measurements and acceptance evidence.**<br>• Real numbers per device: render FPS, pose and segmentation rate, latency.<br>• Demonstration of each acceptance item on desktop Chrome, Android Chrome and iPhone Safari.<br>• Failures reported honestly in `docs/qa/phase-14/evidence.md`. |

## Acceptance (Milestone 1)
Each item is demonstrated, not inferred from unit tests:
1. Front-facing live try-on.
2. Left and right rotation.
3. Arms raised and lowered.
4. Hands crossing the chest, drawn in front of the garment.
5. Moving closer and farther from the camera.
6. Switching between the 3 variants.
7. Capturing and saving the preview.
8. Tracking loss and recovery.
9. Measured performance.
10. Works on mobile and desktop.

Remaining limitations are listed openly.

## Targets (measured, not promised)
- Render: 24–30 FPS where supported.
- Pose: 15–30 Hz.
- Segmentation: 8–15 Hz.
