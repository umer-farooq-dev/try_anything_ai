# Phase 6 — AI 3D Asset Factory

| Field | Value |
|---|---|
| Release | R1 |
| Effort | 3–4 weeks |
| Depends on | Phase 3 (+5 for credits in the control console), ADR-021 accepted |
| Docs to read | 04 §5, 05 §2.13, 06 (asset), 07 F6, ADR-013/015/018 |

## Goal
Product photos become validated, correctly scaled GLB assets through an automated pipeline with mandatory human approval.

## Out of scope
- Live AR rendering (Phase 7). - Watch templates (Phase 9). - Clothing 3D (never in this roadmap).

## Tasks
| ID | Task |
|---|---|
| P6-T01 | Models: TryOnAsset, AssetVersion, MaterialVariant, AssetGenerationJob, QAReview, ModelRegistryEntry + control screens |
| P6-T02 | `InferenceProvider` interface (`tryon/providers/base.py`) with `remove_background`, `image_to_3d`, `vton`; FakeInferenceProvider (fixtures) |
| P6-T03 | `gpu_service` FastAPI: HMAC auth, `/v1/bg-remove` (rembg), `/v1/image-to-3d` (TRELLIS.2 pinned), signed URL I/O, `/healthz`; Dockerfile (CUDA) |
| P6-T04 | Candidate selector + `request_generation` + job pipeline tasks (F6) with ModelRegistry check (refuse non-commercial/unregistered) |
| P6-T05 | Scaling: fit bounding box width to FRAME_WIDTH_MM (glasses) / CASE_DIAMETER_MM (watch); origin at anchor; axes convention (+Y up, −Z forward, metres) |
| P6-T06 | Glasses template: replace generated temples with template temple meshes sized by TEMPLE_MM; hinge points from front bbox |
| P6-T07 | Validators: opens, textures present, triangle budget (low ≤ 30k, high ≤ 80k), bytes budget (`10` §1), dimensions ±3%, normals, no floating parts > 1% volume, watertight-ish check, anchor present |
| P6-T08 | Optimize: gltf-transform (dedup, weld, meshopt, texture resize 1024/2048, KTX2 behind flag), LOD low/high, headless thumbnails front/side/top |
| P6-T09 | Review queue `/control/assets/review/` with `<model-viewer>` side-by-side, checklist, approve/reject/send-to-artist; publish; rollback |
| P6-T10 | MaterialVariant editor: pick variant → base color/texture override → live preview |
| P6-T11 | External GLB upload path (ARTIST/PARTNER_CAD) through same validators |
| P6-T12 | Publish side-effects: copy to public-assets, set active_version, recompute Product.tryon_mode (VIEWER_360 for bags/shoes, LIVE_3D for glasses), CDN purge; VIEWER_360 inline viewer on PDP |

## Acceptance criteria (Given / When / Then → automated test per line unless marked MANUAL)
- Given product without CLEAN_PRODUCT image, then job FAILED NO_CLEAN_IMAGE and no GPU call.
- Given source policy media_transform_allowed=false, then generation refused.
- Given model not in registry or commercial_allowed=false, then LICENCE_BLOCKED.
- Given same product+media requested twice, then one job (idempotent).
- Given GLB 5% wider than FRAME_WIDTH_MM after scaling, then validator fails dimensions.
- Given AUTO_VALIDATED version, when publish called without approval, then INVALID_STATE_TRANSITION.
- Given published v2, when rollback to v1, then active_version=v1, v2 RETIRED, tryon-config returns v1.
- Given variant with MaterialVariant, then tryon-config includes its overrides.
- MANUAL: pilot glasses yield report (auto-pass %, reviewer minutes).

## Exit gate
≥ 80% of pilot glasses HUMAN_APPROVED; avg review < 5 min; no unapproved AI asset reachable publicly.
