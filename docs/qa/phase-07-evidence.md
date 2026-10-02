# Phase 7 — evidence and gate record

| Field | Value |
|---|---|
| Decision | Automated items PASS; **GO pending** the signed device matrix on real phones with a published model (MANUAL, below) |
| Reviewed by | Claude Code, 2026-10-02 |
| Scope | Face (glasses, sunglasses, earrings, necklace) and hand (watch, bracelet, ring) live try-on on one engine (ADR-021 final, founder 2026-10-02) |

## Exit gate (phase-07.md)
| Gate item | Result |
|---|---|
| Signed device matrix + asset QA pass | MANUAL: needs at least one published LIVE_3D model (Phase 6 pilot on the GPU server, or a GLB upload). Then 3D assets → Assets → the live version → Device QA: test iPhone/Safari, Android/Chrome and a desktop browser against the six checks (±60° yaw, hidden behind head/hand, ≥ 24 FPS, start < 3 s, true scale, colour switch) |
| No privacy leak | PASS: `e2e/test_phase7_live.py::test_P7_T12_live_session_sends_no_picture` — full session in Chromium with a fake camera and the real tracker; no body > 2 KB except events, no image/video/multipart, no landmark/matrix data, no CSP violation |
| Dashboards show start/render/complete rates | PASS: 3D assets → Live try-on report (per kind, failures, devices; 1/7/30/90 days) — `test_P7_console_settings_report_and_device_matrix` |

## Acceptance criteria → tests
| Criterion | Test |
|---|---|
| Glasses transform within 2 mm (synthetic matrix) | `ui/tests/tryon.test.js` › "places the bridge anchor within 2 mm" (frontal and 45° yaw) |
| One-Euro: jitter variance −60 %, lag ≤ 100 ms | `ui/tests/tryon.test.js` › "cuts jitter variance by ≥ 60 %" (measured −87 %, 64 ms with the default β 10) |
| Permission denied → FAILED PERMISSION_DENIED, reservation released | `test_P7_permission_denied_fails_the_session_and_releases` |
| `/rendered` twice → one COMMIT | `test_P7_first_render_commits_exactly_once` |
| Colour swatch → no GLB re-download, material swap < 300 ms | GLB cache by URL + material overrides on the loaded model (`scene.js`, perf mark `tryon-material-swap`); MANUAL timing on the device matrix |
| No payload > 2 KB except events; no `image/*` upload | `test_P7_T12_live_session_sends_no_picture` |
| Device matrix (±60° yaw, temples hidden, ≥ 24 FPS, start < 3 s) | MANUAL (Device QA page) |

Other checks: consent first (`test_P7_T07_camera_consent_comes_first`), idempotency + guest limit
(`test_P7_same_idempotency_key_is_one_session_and_guest_limit_asks_signup`), unpublished product refused,
stale sessions abandoned and released, tryon-config live fields, alignment report without picture.

## Found and fixed on the way
- The PDP 360° viewer (Phase 6) set inline styles that the CSP blocked: the CSP now has
  `style-src 'self' 'unsafe-inline'` (docs/09 §4) and the PDP style moved to the stylesheet.
- `connect-src` lacked the `CDN_BASE_URL` origin, so a published GLB could be blocked unless `CDN_ORIGIN` was set.
