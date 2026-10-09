# ADR-014: Dress try-on: front-view photo VTON, provider-neutral

- **Status:** SUPERSEDED as the main dress try-on by ADR-032 (2026-10-09). This photo flow remains as the optional "HD photo".
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
Founder accepts front-only for dresses; live 3D clothing is not viable now.

## Decision
- Capture in browser with PoseLandmarker guidance → auto-capture → direct signed upload → job.
- `InferenceProvider.vton(person_url, garment_url, garment_type, options) -> result_url` with implementations
  `SelfHostedFashnProvider` (gpu-service) and `CommercialVtonProvider` (chosen in Phase 0).
- Color switch = new job with same upload + other variant's garment image; cache by (upload, variant).
- Beta flag `vton_enabled` default off until gates pass.
- Non-commercial models forbidden (IDM-VTON, CatVTON).

## Consequences
+ Realistic result. - Not live; GPU cost per result.

## Alternatives considered
Live 2D overlay (rejected: looks fake).
