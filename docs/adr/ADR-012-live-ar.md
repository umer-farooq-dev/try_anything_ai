# ADR-012: Live AR runs entirely in the browser

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
Real-time try-on needs <50 ms per frame and privacy.

## Decision
- @mediapipe/tasks-vision FaceLandmarker (with `outputFacialTransformationMatrixes`), HandLandmarker; run in a
  Web Worker; model files self-hosted on CDN (pinned versions).
- Three.js renders GLB; head occluder mesh (depth-only) hides temples behind head.
- Smoothing: One-Euro filter on transform components.
- Category plugin contract (see `08-frontend-architecture.md` §5).
- Nothing but aggregate telemetry leaves the device.

## Notes (2026-10-02, Phase 7)
- Face (glasses, earrings, necklace) and hand (watch, bracelet, ring) plugins ship together (ADR-021 final).
- tasks-vision runs in a module worker with its "module" wasm build; three.js and tasks-vision are vendored as
  files (the CSP allows no inline import map). Every tuning number is a console setting returned by tryon-config.
- CSP gains `style-src 'self' 'unsafe-inline'` (the model-viewer component sets inline styles) and the
  `CDN_BASE_URL` origin in `connect-src`.

## Consequences
+ Privacy, latency, zero GPU cost. - Device variance → supported-device matrix.

## Alternatives considered
Server-side AR (rejected).
