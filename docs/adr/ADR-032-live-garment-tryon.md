# ADR-032: Clothes are tried on live, on the device, like every other product

- **Status:** ACCEPTED (supersedes ADR-014 as the main dress try-on; ADR-014's photo flow stays as the optional "HD photo")
- **Date:** 2026-10-09
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
The purpose of the product is clothes: shoppers (mostly women) want to see a dress on themselves. The founder's
requirement: the shopper opens the camera, steps back, and the selected dress appears on her body **in real time**,
the same way glasses appear on the face (ADR-012). A flow where a photo is uploaded and an AI returns a picture is
not the product: any general chatbot can already do that, and it needs a server GPU for every try (cost, waiting,
the shopper's photo leaves the device).

ADR-014 had chosen the photo flow and rejected a live 2D overlay as "looks fake". That trade-off is reversed:
live comes first; realism is improved step by step and by the optional HD photo.

## Decision
- **Mode:** clothing categories use try-on mode `LIVE_2D` (already in the mode list, 08 §4). The camera stays on
  the device; no frame, landmark or photo leaves it (ADR-012 rules apply unchanged).
- **Once per product (server side, batch GPU):** the garment is cut out of the brand's picture into a
  **garment layer**: a transparent image (front view) plus anchor points (neck, shoulders, sleeve ends, waist,
  hem). From a clean product picture this is background removal; from an on-model picture it is garment
  segmentation (the model is removed). One layer per colour variant. Like 3D drafts (ADR-013) a layer is
  **never published without human approval** in the console.
- The GPU for this batch work need not be our own server: any runner (a Colab/Kaggle notebook, a rented GPU or
  our GPU server later) pulls the list of pending products through a token-protected API and uploads the
  results into the review queue. The token is created in the console and stored encrypted (ADR-031). Only models
  registered as cleared for commercial use in "AI model licences" may run. The same runner API also serves
  image → 3D drafts for glasses/accessories.
- **On the device, every frame:** the vision worker runs MediaPipe PoseLandmarker (body points) and a person
  segmentation mask. The renderer (WebGL) warps the garment layer onto the body with a mesh warp driven by the
  landmarks (shoulders, elbows, hips, knees), smoothed with the One-Euro filter. Arms and hands in front of the
  body are drawn over the garment using the segmentation mask. Target ≥ 24 FPS on supported devices; the same
  performance ladder as 08 §5.3.
- **Guidance:** reuses `bodyGuide.js` (step back, full body, stand straight) but runs continuously, no capture.
- **Plugin:** `plugins/garment.js` with kinds TOP / BOTTOM / FULL_BODY (from the category's `garment_type`);
  every tuning number (anchor offsets, warp stiffness, smoothing, fade angle) is a console setting returned by
  `tryon-config`, nothing hardcoded.
- **Colour switch** swaps the variant's garment layer instantly, no server call.
- **HD photo (optional, later):** the ADR-014 photo flow (Phase 8, already built) remains behind `vton_enabled`
  as a "Make an HD photo" button under the live view. It needs a server GPU per request and is switched on only
  after its own gates (model licence, privacy assessment, cost).

## Consequences
+ The core promise works: every product, clothes included, is tried on live; no server GPU per try, no waiting,
  the shopper's image never leaves the phone, cost per try ≈ 0.
+ Server GPU is only needed in batches when new products arrive (3D drafts and garment layers).
- A 2D layer does not simulate fabric: no real draping or folds; front view looks best, and when the shopper
  turns more than about 30° the layer is faded/hidden. Dupatta and very wide hems are approximated.
- Quality depends on the brand's pictures; on-model pictures need a good garment segmentation model
  (OQ-14). The founder judges the look on real dresses on a phone before the full rollout (P13 gate).

## Alternatives considered
- Photo VTON as the main flow (ADR-014): realistic but not live, GPU cost per try, photo leaves the device;
  kept only as the optional HD photo.
- Live 3D clothing with cloth simulation and body avatars: not achievable in a browser/phone at this quality
  and budget today; revisit when on-device models allow.
- Streaming camera frames to a server GPU for live generation: latency, cost and privacy (same reasons as
  ADR-012).
