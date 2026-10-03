# Phase 9 — evidence and gate record

| Field | Value |
|---|---|
| Decision | Automated items PASS; **GO pending** the watch device/quality check on real wrists (MANUAL, docs/qa/pending-manual.md #12) |
| Reviewed by | Claude Code, 2026-10-03 |
| Founder decisions | 2D try-on (the product's own photo, no GPU) for every wearable, live without a reviewer when its checks pass; simple console (technical pages under Advanced) |

## Exit gate (phase-09.md)
| Gate item | Result |
|---|---|
| Watch passes device/quality gate | MANUAL: needs staging over HTTPS and a published watch (2D cut-out is enough) |
| Third category addable via plugin only | PASS: a kind is a KindProfile row (mode, anchor, size rule, start position, live switch) plus a plugin entry in `plugins.js`; earrings, necklace, watch, bracelet and ring run on the same engine and API |

## Acceptance criteria → tests
| Criterion | Test |
|---|---|
| Watch case centre within 3 mm on a synthetic hand | `ui/tests/tryon.test.js` › "puts the watch case centre within 3 mm" |
| Handedness mirrored correctly | `ui/tests/tryon.test.js` › "mirrors handedness" |
| Kind switched off → 3D falls back to VIEWER_360, 2D to NONE; glasses unaffected | `test_P9_T06_kind_switch_off_hides_2d_and_falls_back_for_3d_others_unaffected` |
| Low-tier device → low LOD | `test_P9_low_tier_devices_get_the_light_model` |
| No accounts/catalog/subscriptions changes in this phase's diff | PASS (diff touches assets, tryon, website, control and the try-on JS only) |
| MANUAL: slow wrist rotation across skin tones, light, both hands | pending-manual #12 |

Other checks: 2D cut-out made and published from the photo (`test_P9_2d_tryon_is_made_from_the_photo...`), blank
photo rejected and no 3D licence needed for 2D, auto-publish switch, per-kind start calibration, earrings hidden on
the ear turned away (`tryon.test.js`), privacy e2e now runs in LIVE_3D and LIVE_2D.

## Found and fixed on the way
- 2D cut-outs load as images: the CSP `img-src` now lists the storage/CDN origin (the 2D e2e fails without it).
