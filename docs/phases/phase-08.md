# Phase 8 — Camera-guided dress photo try-on (front view)

| Field | Value |
|---|---|
| Release | R2 (R1 if clothing-first) |
| Effort | 4–6 weeks |
| Depends on | Phase 5 (+Phase 3 classifier); OQ-4 resolved |
| Docs to read | 04 §8, 05 §2.7, 06 (upload, job), 07 F3, 08 §5.2, 09 §1–2, 10, ADR-014/015 |

> **2026-10-09, ADR-032:** clothes are tried on live (Phase 13). This photo flow stays as the optional
> "HD photo" behind `vton_enabled`.

## Goal
User is guided to stand correctly, photo is auto-captured, and a realistic front-view image of them wearing the dress (with arms) returns within target time; color switching reuses the same photo.

## Out of scope
- Live video try-on. - 360°/side views of clothing. - Size recommendation.

## Tasks
| ID | Task |
|---|---|
| P8-T01 | Models VtonUpload, TryOnJob, TryOnResult + control screens (no image preview for staff). *Done: models + console Photo try-on queue (numbers only; staff never see a photo).* |
| P8-T02 | Upload flow: `/tryon/uploads` signed PUT (content-length-range, type), `/complete` → validation task (magic bytes, Pillow decode limits, ClamAV, EXIF strip + re-encode, person count via pose detection). *Done: signed PUT bound to type and exact size; validation task: magic bytes, Pillow pixel limit, size, ClamAV (clamd container), one person (MediaPipe pose, CPU), EXIF dropped by re-encoding.* |
| P8-T03 | `InferenceProvider.vton` implementation for OQ-4 winner (+ Fake); gpu_service `/v1/vton` if self-hosted. *Contract done (gpu_service `/v1/vton`, provider client, fake for tests). The model itself waits on the GPU and a commercial-licence model (pending-manual #10, #11); until one is registered in AI model licences, jobs fail POLICY and nothing is charged.* |
| P8-T04 | Garment selection: variant's best image by image_class (CLEAN_PRODUCT > ON_MODEL), garment_type from category. *Done: `catalog.selectors.garment_media` (variant image first, CLEAN_PRODUCT before ON_MODEL, rights approved) + source transform rights.* |
| P8-T05 | Job lifecycle tasks with priority (PRIORITY_QUEUE), retries (max 3 on retryable), timeouts, admission control (`10` §5). *Done: gpu-vton queue, PRIORITY_QUEUE plans first, TIMEOUT/PROVIDER_DOWN retried up to max_attempts, admission control (queue wait, daily cap).* |
| P8-T06 | Usage: reserve TRYON_PHOTO on create, commit/release per `06`; cache hit (upload, variant) = no charge. *Done: reserve on create, commit on SUCCEEDED, release on FAILED/CANCELED; cached (photo, colour) costs nothing.* |
| P8-T07 | Color switch endpoint `/tryon/jobs/{id}/variant`. *Done.* |
| P8-T08 | Retention tasks: upload expiry 24 h (or reuse window), result expiry 30 d; delete endpoints. *Done: hourly `tryon.expire_vton`; DELETE upload (cascades results) and result.* |
| P8-T09 | Website capture (try page + JS): PoseLandmarker guide (`08` §5.2), countdown, retake, upload progress, age confirmation checkbox, consent sheet. *Done: /p/<slug>/photo/ — age check, PHOTO_UPLOAD (+ optional PHOTO_REUSE) consent, PoseLandmarker guide in the vision worker, 1.5 s hold, countdown, capture ≤ 1920 px, retake, upload progress.* |
| P8-T10 | Website result (JS): progress UI (polling), result view with 'style preview' label, swatch bar → variant job, delete, fallback message for unsupported garment. *Done: polling progress, "Style preview" label, colour swatches → variant job, delete, guidance for unusable photos / unsupported items.* |
| P8-T11 | Control: GPU queue dashboard, cost per result, failure reasons, model version; quality flag review (metadata only). *Done: console → 3D assets → Photo try-on queue (waiting, GPU seconds, cost per result, failures, refusals, model versions, flagged results).* |
| P8-T12 | Golden set evaluation script + scoring sheet storage `docs/qa/phase-08/`. *Done: `manage.py vton_golden` writes scoring sheets to docs/qa/phase-08/ (pictures never committed).* |

## Acceptance criteria (Given / When / Then → automated test per line unless marked MANUAL)
- Given upload with PNG header but EXE content, then REJECTED BAD_TYPE.
- Given image with 2 people, then REJECTED MULTIPLE_PEOPLE.
- Given job created twice with same key, then one job.
- Given provider TIMEOUT 3 times, then FAILED TIMEOUT and reservation released.
- Given (upload, variant) result exists, then new job request returns cached result with no ledger entry.
- Given upload expires, then object deleted and dependent jobs cannot start (410 EXPIRED).
- Given another subject requests job/result, then 404.
- Given vton_enabled switch off, then endpoints 503 FEATURE_DISABLED and UI hides CTA.
- Unit: bodyGuide returns `guide.step_back` when body height > 90% of frame; countdown only after 1.5 s all-rules-pass.
- MANUAL: golden set meets threshold per garment type decided at Phase 0; p95 latency and cost within ceiling.

## Exit gate
Beta stays off until licence, privacy assessment, per-type quality threshold and cost ceiling pass.
