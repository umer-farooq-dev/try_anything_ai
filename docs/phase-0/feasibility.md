# Glasses feasibility protocol

## Run the lab

From `prototypes/phase0-ar`, run `npm ci --ignore-scripts`, then `npm start`.
Open http://localhost:8765. Select an approved Face Landmarker `.task` model from
the official model reference, optionally select an approved self-contained GLB,
consent and Start. Stop and export the aggregate report. No model is bundled or
automatically downloaded. Record its source/license alongside report checksum.

Model reference:
https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker

The server binds loopback only. Physical-phone tests require an explicitly
configured HTTPS test host or local browser forwarding; plain LAN HTTP will not
provide the secure camera context. Deployment is a separate task.

## What this prototype establishes

Camera lifecycle, Face Landmarker inference and approximate eye-anchored overlay,
WebGL2 rendering, self-contained GLB load and local report export. Synthetic
glasses are original procedural geometry, not a merchant asset. The lab does not
validate physical size, yaw/pitch calibration, occlusion or product appearance.
Synchronous inference and approximate two-eye anchoring are prototype limitations
to address after measurement. Timing reports use the last 1800 processed frames.

## 20-device/browser matrix

Record 20 distinct physical device/browser combinations. Planned allocation:
6 iPhone/iPad Safari, 8 Android Chrome across low/mid/high tiers, 2 desktop Chrome,
2 Windows Edge, 2 macOS Safari. Actual model/OS/browser versions and testers are
pending. Sample allocation is not evidence that these devices passed.

For each record: case ID, device/OS/browser versions, tester/date, build commit,
model checksum, approved GLB reference, network profile, cold/warm model load,
GLB time, p95 inference, tracking FPS, face-loss recovery and observed alignment.
Run three 60-second sessions after warm-up; include permission denial/retry,
stop/restart, background tab, portrait/landscape, low light, face absent/reappears,
normal head motion, existing glasses, partial occlusion and varied skin tones.
Keep face footage out of evidence unless separately consented and necessary.

Pass per supported cohort: camera released on Stop/hide/navigation; denial has
usable recovery; no frames/landmarks in network requests; >=24 tracking FPS
(target 30); model/AR startup and GLB load <3s excluding permission response under
recorded network/cache conditions. Manual alignment must stay usable in normal
motion; occlusion and true 3D pose remain a Phase 6 gate. Failures produce explicit
unsupported/fallback rules. Do not average away failing low-end cohorts.

## Results

Physical device runs: 0/20. Model inference and GLB visual validation: pending
reviewed model/asset files and physical tester. Automated syntax/server checks do
not satisfy this gate. Feed reconciliation: pending approved merchant sample.
