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

## Consequences
+ Privacy, latency, zero GPU cost. - Device variance → supported-device matrix.

## Alternatives considered
Server-side AR (rejected).
