# F4 — Universal on-device real-time engine

Status: implemented on top of the existing storefront try-on runtime.

The shared `tryon/runtime.js` layer is now the common browser engine for every
category plugin. It detects WebGL/WebGPU and camera/worker/image-bitmap
capabilities, assigns a deterministic LOW/MID/HIGH tier, validates the
database-provided try-on manifest, schedules one camera frame at a time, and
keeps occlusion masks in a stable order. Camera frames remain local; only
session telemetry and aggregate FPS are sent to the API.

`live.js` consumes this layer without a second camera loop. Existing tracker
workers, smoothing, guidance and Three.js scene code remain the implementation
of their respective interfaces. A failed capability or malformed manifest
always opens the configured gallery fallback.

## No-hardcoding and mobile contract

The product `tryon-config` remains the source of mode, tracker, asset version,
calibration and live tuning. The same manifest fields are consumable by the
Flutter client; the browser-only scheduler is an adapter, not a new category
rule. No camera frame, image, landmark or mask is uploaded.

## Exit evidence

- Shared runtime unit tests cover capability tiers, manifest validation,
  occlusion ordering and bounded FPS windows.
- Existing worker, smoothing, plugin and lifecycle tests remain unchanged.
- Clothing deformation and garment masks are intentionally F5 work; this phase
  supplies their runtime contract and does not claim to fix pasted-shirt fit.
