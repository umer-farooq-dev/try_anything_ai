# Phase 6 — evidence and gate record

| Field | Value |
|---|---|
| Decision | Automated items PASS; **GO pending** the pilot on the founder's GPU server (MANUAL, below) |
| Reviewed by | Claude Code, 2026-10-02 |
| Decisions | ADR-021 accepted (all categories on one foundation); OQ-4 resolved: self-hosted, open-source models only |

## Exit gate (phase-06.md)
| Gate item | Result |
|---|---|
| ≥ 80 % of pilot glasses HUMAN_APPROVED | MANUAL: needs the GPU server (NVIDIA GPU) with TRELLIS installed (`gpu_service/README.md`), the console GPU server page active and both models listed in AI model licences. Then 3D assets → Generate in bulk for the glasses brands, review, and read the approval share on the Generation jobs page |
| Average review < 5 min | MANUAL with the pilot: Generation jobs shows the average review seconds (from QAReview.seconds_spent) |
| No unapproved AI asset reachable publicly | PASS: `test_P6_no_unapproved_asset_is_public` (tryon-config returns NONE until publish); drafts live only in the private bucket behind 5-minute signed URLs; only HUMAN_APPROVED → PUBLISHED sets `active_version` |

## Acceptance criteria → tests (`apps/assets/tests/test_asset_factory.py`)
| Criterion | Test |
|---|---|
| No CLEAN_PRODUCT image → FAILED NO_CLEAN_IMAGE, no GPU call | `test_P6_T04_no_clean_image_fails_without_a_gpu_call` |
| media_transform_allowed=false → refused | `test_P6_T04_source_policy_without_transform_right_refuses` |
| Model not registered / not commercial → LICENCE_BLOCKED | `test_P6_T04_unregistered_or_non_commercial_model_is_licence_blocked`, `test_P6_T04_gpu_reporting_another_model_is_licence_blocked` |
| Same product + media twice → one job | `test_P6_T04_same_product_and_image_twice_is_one_job` |
| GLB 5 % wider than FRAME_WIDTH_MM → dimensions fail | `test_P6_T07_glb_five_percent_too_wide_fails_dimensions` |
| AUTO_VALIDATED publish without approval → INVALID_STATE_TRANSITION | `test_P6_T09_publish_needs_approval_and_rollback_restores_v1` |
| Rollback to v1 → active v1, v2 RETIRED, tryon-config returns v1 | same test |
| Variant with MaterialVariant → tryon-config has its overrides | `test_P6_T10_material_overrides_reach_tryon_config` |
| Pilot yield report | MANUAL (above) |
| gpu_service HMAC contract | `gpu_service/tests/test_service.py` (CI job `gpu`) |
