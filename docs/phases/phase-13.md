# Phase 13 — Live dress try-on on the device

| Field | Value |
|---|---|
| Release | R2 (runs before Phase 12, so launch includes clothes) |
| Effort | 4–6 weeks |
| Depends on | Phase 6 (asset review, AI model licences), Phase 7 (live engine), Phase 8 (body guide, garment_media) |
| Docs to read | ADR-032, ADR-012, ADR-013, ADR-031, 08 §4–5, 09 §1–2, 10 |

## Goal
A shopper picks a dress, taps Try On, steps back, and sees the dress on her body live in the camera, moving with
her, on her own phone. No photo is uploaded and no server GPU runs per try. Colour swatches swap the dress
instantly.

## Out of scope
- Cloth simulation, 3D garments, 360° views (ADR-032 alternatives).
- Size recommendation.
- Switching on the HD photo (Phase 8 flow) — separate gates, pending-manual #19–21.

## Tasks
| ID | Task |
|---|---|
| P13-T01 | **Prototype first:** 5 real dresses from the catalog (shirt, kurta, lawn suit, dress, trousers), layers prepared by hand, live warp on the website. Founder tries them on a phone; go/no-go before T02. |
| P13-T02 | GarmentLayer asset (per variant): transparent image, anchor points, source image, model used, status DRAFT → REVIEW → PUBLISHED; console review queue with approve/reject and anchor editing (reviewers see brand pictures only). |
| P13-T03 | Layer preparation: clean product picture → background removal; on-model picture → garment segmentation; anchors detected automatically. Only models cleared in "AI model licences". |
| P13-T04 | Batch runner API (`/api/v1/runner/...`): list pending work (garment layers and 3D drafts), upload results into review; runner token created in the console, stored encrypted, write-only (ADR-031); every call audited. Notebook for Colab/Kaggle in `gpu_service/notebooks/`. |
| P13-T05 | Vision worker: PoseLandmarker + person segmentation in the existing module worker; GPU delegate with CPU fallback. |
| P13-T06 | `plugins/garment.js`: mesh warp of the layer on the landmarks, One-Euro smoothing, arms/hands drawn in front via the mask, fade when turned > fade angle; kinds TOP / BOTTOM / FULL_BODY. |
| P13-T07 | Continuous body guidance in the live view (reuse `bodyGuide.js` rules and translation keys). |
| P13-T08 | `tryon-config` returns the garment layer per variant + anchors + console tuning settings; colour swatches swap layers without a server call. OpenAPI regenerated for the Flutter app. |
| P13-T09 | Console → Advanced → Live dress settings (all tuning numbers) and device QA rows for the garment plugin. |
| P13-T10 | PDP: clothing products with a published layer show **Try On (live)**; the Phase 8 photo flow becomes "Make an HD photo" under the live view, shown only when `vton_enabled` is on. |

## Acceptance criteria
- The live view runs ≥ 24 FPS on the supported-device matrix (mid-tier phone), the layer stays on the shoulders
  while the shopper moves; no network request carries a camera frame or landmarks (E2E checks requests).
- A layer cannot be published without approval; a model not cleared for commercial use cannot be used by the runner.
- Runner API rejects a missing/wrong token (401) and never returns secrets.
- Colour switch shows the other variant's layer without a request.
- Products without a published layer fall back to the gallery (or HD photo when on).
- MANUAL: founder accepts the look on real Pakistani dresses on a phone (P13-T01 and final gate).
