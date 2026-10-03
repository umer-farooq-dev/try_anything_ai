# Phase 8 — evidence and gate record

| Field | Value |
|---|---|
| Decision | Automated items PASS. **Beta stays OFF** (`vton_enabled` off) until the exit gate: a commercial-licence model on our GPU server, privacy assessment, per-type quality threshold (golden set) and cost ceiling — pending-manual #10, #11, #19, #20 |
| Reviewed by | Claude Code, 2026-10-04 |

## Acceptance criteria → tests
| Criterion | Test |
|---|---|
| PNG header but EXE content → REJECTED BAD_TYPE | `apps/tryon/tests/test_vton.py::test_P8_T02_upload_checks_reject_disguised_files_and_crowds` |
| 2 people → REJECTED MULTIPLE_PEOPLE | same test (also TOO_SMALL, NO_PERSON, MALWARE, EXIF removed) |
| Same key twice → one job | `test_P8_jobs_are_idempotent_charged_once_and_colour_switch_is_cached` |
| Provider TIMEOUT 3 times → FAILED TIMEOUT, reservation released | `test_P8_provider_timeouts_retry_then_fail_and_release` |
| Cached (upload, variant) → no ledger entry | `test_P8_jobs_are_idempotent_…` |
| Upload expires → object deleted, jobs cannot start (410 EXPIRED) | `test_P8_expired_photo_is_deleted_and_cannot_start_jobs` |
| Another subject → 404 | `test_P8_other_people_get_404_and_owners_can_delete` |
| vton_enabled off → 503 FEATURE_DISABLED, UI hides CTA | `test_P8_switch_off_disables_the_endpoints_but_not_deleting` |
| Unit: bodyGuide step_back > 90%; countdown only after 1.5 s | `ui/tests/photo.test.js` |
| MANUAL: golden set threshold per garment type; p95 latency and cost | pending-manual #19 (needs the GPU + model) |

Other checks: no cleared model → FAILED POLICY + release (`test_P8_no_cleared_model_means_no_run`), admission control
(`test_P8_admission_control_…`), console pages, PDP call to action and capture page (`test_P8_T09_…`), golden-set
command keeps no picture in storage (`test_P8_T12_…`), browser E2E: the pose model loads in the worker, the guide
answers, nothing is uploaded, no CSP error (`e2e/test_phase8_photo.py`).

## Found and fixed on the way
- The `private-uploads` lifecycle deleted every photo after 1 day, which would have broken the reuse option: photos
  are now tagged short/long and the 24 h backstop applies to short ones.
- Browsers need a CORS rule to PUT into `private-uploads`; `init_storage` now sets it from `STORAGE_CORS_ORIGINS`.
