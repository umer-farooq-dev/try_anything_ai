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
| P6-T01 | Models: TryOnAsset, AssetVersion, MaterialVariant, AssetGenerationJob, QAReview, ModelRegistryEntry + control screens. *Done: `assets` app with every docs/04 §5 model, plus console-edited `AssetSettings` (budgets, tolerances, nightly batch), `KindProfile` per category kind (mode, which measurement sets the size or a default size, axis, anchor, occluder, glasses template on/off — seeded for GLASSES, SUNGLASSES, WATCH, BRACELET, RING, EARRINGS, NECKLACE, BAG, SHOES) and `GpuServiceConfig` (our server's address + encrypted secret, timeouts, cost per GPU second). Console: 3D assets → Review queue, Assets, Generation jobs, Generate in bulk, 3D settings, AI model licences; System settings → GPU server.* |
| P6-T02 | `InferenceProvider` interface (`tryon/providers/base.py`) with `remove_background`, `image_to_3d`, `vton`; FakeInferenceProvider (fixtures). *Done: `apps/tryon/providers/base.py` (`remove_background`, `image_to_3d`, `vton`, `health`), `GpuServiceProvider` (HMAC-signed JSON, signed storage URLs, no third-party API) and `FakeInferenceProvider` (automated tests only, `INFERENCE_FAKE_PROVIDER` in test settings; local and production always use our GPU server).* |
| P6-T03 | `gpu_service` FastAPI: HMAC auth, `/v1/bg-remove` (rembg), `/v1/image-to-3d` (TRELLIS.2 pinned), signed URL I/O, `/healthz`; Dockerfile (CUDA). *Done: `gpu_service/` FastAPI (`/v1/bg-remove` rembg, `/v1/image-to-3d` Microsoft TRELLIS, `/v1/vton` reserved for Phase 8, `/healthz` listing loaded models); HMAC `X-GPU-Signature` over timestamp + body (±300 s); CUDA Dockerfile, `scripts/install_trellis.sh` (pinned commit), README with the server steps; CI job runs its contract tests with fake runners. The founder's server must have an NVIDIA GPU for TRELLIS.* |
| P6-T04 | Candidate selector + `request_generation` + job pipeline tasks (F6) with ModelRegistry check (refuse non-commercial/unregistered). *Done: candidate = primary/first CLEAN_PRODUCT image with display rights; refusals without a GPU call become FAILED jobs (NO_CLEAN_IMAGE, NO_DIMENSIONS, LICENCE_BLOCKED); source policy must allow media transformation; idempotent per product + image sha (+ attempt), max jobs per product per day from settings; ModelRegistry checked before the run and again against the model the GPU reports. Pipeline on the `assets` queue, retried while the GPU server is down; GPU seconds and cost per job.* |
| P6-T05 | Scaling: fit bounding box width to FRAME_WIDTH_MM (glasses) / CASE_DIAMETER_MM (watch); origin at anchor; axes convention (+Y up, −Z forward, metres). *Done: `geometry.scale_to` fits the profile's axis to the product measurement (FRAME_WIDTH_MM, CASE_DIAMETER_MM, EARRING_DROP_MM …) or the profile's default size; origin at the bounding-box centre; +Y up, front toward +Z, metres; calibration (anchor, offsets, rotation, occluder, LOD per device) stored per version and editable before publishing.* |
| P6-T06 | Glasses template: replace generated temples with template temple meshes sized by TEMPLE_MM; hinge points from front bbox. *Done: glasses keep the generated front and get straight template temples of TEMPLE_MM hinged at the front's outer top corners (switchable per kind).* |
| P6-T07 | Validators: opens, textures present, triangle budget (low ≤ 30k, high ≤ 80k), bytes budget (`10` §1), dimensions ±3%, normals, no floating parts > 1% volume, watertight-ish check, anchor present. *Done: opens, colour/texture present, triangles and bytes (high/low) within settings, measured size within the tolerance %, normals finite, loose pieces under the limit, open-edge share ≤ 5 %, anchor set for live try-on; report stored on the version (DRAFT → AUTO_VALIDATED or REJECTED).* |
| P6-T08 | Optimize: gltf-transform (dedup, weld, meshopt, texture resize 1024/2048, KTX2 behind flag), LOD low/high, headless thumbnails front/side/top. *Done (CPU, no Node at run time): debris removal, quadric decimation to the high/low triangle budgets (fast-simplification), texture limits, GLB export per LOD, headless flat-shaded front/side/top thumbnails. meshopt/Draco compression and KTX2 stay behind a future flag (ADR-013 note).* |
| P6-T09 | Review queue `/control/assets/review/` with `<model-viewer>` side-by-side, checklist, approve/reject/send-to-artist; publish; rollback. *Done: review page with the product photo beside `<model-viewer>` (vendored, Apache-2.0), validation report, six-point checklist (all required to approve), notes (required to reject/send to artist), review time recorded; publish (re-auth) and rollback / take-off-site on the asset page.* |
| P6-T10 | MaterialVariant editor: pick variant → base color/texture override → live preview. *Done: per-variant colour, metal and roughness overrides on draft/approved versions with live preview in the viewer; returned by `tryon-config`.* |
| P6-T11 | External GLB upload path (ARTIST/PARTNER_CAD) through same validators. *Done: GLB upload (artist / brand CAD / upload, ≤ 50 MB) through the same checks, optional rescale to the measurement.* |
| P6-T12 | Publish side-effects: copy to public-assets, set active_version, recompute Product.tryon_mode (VIEWER_360 for bags/shoes, LIVE_3D for glasses), CDN purge; VIEWER_360 inline viewer on PDP. *Done: publish copies both LODs to `public-assets` under version-specific keys (no CDN purge needed), sets `active_version`, retires the previous one and sets the product's try-on mode from the kind (VIEWER_360 bags/shoes, LIVE_3D wearables); `GET /api/v1/products/{id}/tryon-config` (404 when unavailable, `{mode: NONE}` with nothing live); PDP shows the inline 360° viewer for any live model. Bulk generation per brand/category (founder 2026-10-02) and an optional nightly batch.* |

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
