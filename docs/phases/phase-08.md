# Phase 8 — Camera-guided dress photo try-on (front view)

| Field | Value |
|---|---|
| Release | R2 (R1 if clothing-first) |
| Effort | 4–6 weeks |
| Depends on | Phase 5 (+Phase 3 classifier); OQ-4 resolved |
| Docs to read | 04 §8, 05 §2.7, 06 (upload, job), 07 F3, 08 §5.2, 09 §1–2, 10, ADR-014/015 |

## Goal
User is guided to stand correctly, photo is auto-captured, and a realistic front-view image of them wearing the dress (with arms) returns within target time; color switching reuses the same photo.

## Out of scope
- Live video try-on. - 360°/side views of clothing. - Size recommendation.

## Tasks
| ID | Task |
|---|---|
| P8-T01 | Models VtonUpload, TryOnJob, TryOnResult + control screens (no image preview for staff) |
| P8-T02 | Upload flow: `/tryon/uploads` signed PUT (content-length-range, type), `/complete` → validation task (magic bytes, Pillow decode limits, ClamAV, EXIF strip + re-encode, person count via pose detection) |
| P8-T03 | `InferenceProvider.vton` implementation for OQ-4 winner (+ Fake); gpu_service `/v1/vton` if self-hosted |
| P8-T04 | Garment selection: variant's best image by image_class (CLEAN_PRODUCT > ON_MODEL), garment_type from category |
| P8-T05 | Job lifecycle tasks with priority (PRIORITY_QUEUE), retries (max 3 on retryable), timeouts, admission control (`10` §5) |
| P8-T06 | Usage: reserve TRYON_PHOTO on create, commit/release per `06`; cache hit (upload, variant) = no charge |
| P8-T07 | Color switch endpoint `/tryon/jobs/{id}/variant` |
| P8-T08 | Retention tasks: upload expiry 24 h (or reuse window), result expiry 30 d; delete endpoints |
| P8-T09 | Website capture (try page + JS): PoseLandmarker guide (`08` §5.2), countdown, retake, upload progress, age confirmation checkbox, consent sheet |
| P8-T10 | Website result (JS): progress UI (polling), result view with 'style preview' label, swatch bar → variant job, delete, fallback message for unsupported garment |
| P8-T11 | Control: GPU queue dashboard, cost per result, failure reasons, model version; quality flag review (metadata only) |
| P8-T12 | Golden set evaluation script + scoring sheet storage `docs/qa/phase-08/` |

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
