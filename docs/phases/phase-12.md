# Phase 12 — Production hardening & controlled launch

| Field | Value |
|---|---|
| Release | R3 |
| Effort | 3–4 weeks |
| Depends on | All enabled phases |
| Docs to read | 09, 10, 11, 12 |

## Goal
Withstand realistic traffic and attacks, recover from failures, launch to a measured cohort.

## Out of scope
- New features.

## Tasks
| ID | Task |
|---|---|
| P12-T01 | WAF/CDN rules, CSP/headers (`09` §4), upload isolation review |
| P12-T02 | Rate limits by risk/cost, request size/time limits, graceful degradation paths (`10` §6) |
| P12-T03 | DB index review with real query plans; connection pooling; Redis maxmemory policy |
| P12-T04 | Dashboards + alerts complete (`11` §6); on-call runbooks in `docs/runbooks/` |
| P12-T05 | Backup restore drill; measure RPO/RTO |
| P12-T06 | Chaos checks: kill worker mid-task, source 429 storm, webhook replay, GPU provider outage |
| P12-T07 | Security: ZAP baseline, authz regression suite, dependency/SBOM, focused pentest |
| P12-T08 | Legal texts final (counsel), privacy drills (export, deletion, takedown) |
| P12-T09 | Cohort launch via flags; kill switches verified; support playbooks |
| P12-T10 | API compatibility snapshot saved for Flutter (`docs/api-snapshots/v1-<date>.yaml`) |

## Acceptance criteria (Given / When / Then → automated test per line unless marked MANUAL)
- k6: catalog p95 < 500 ms and error rate < 0.5% at pilot concurrency; VTON admission control engages above capacity.
- No unresolved critical/high security findings.
- Restore drill meets RPO ≤ 15 min, RTO ≤ 4 h (or approved targets).
- Chaos: every scenario recovers without duplicate records or double charges.
- MANUAL: launch checklist signed by founder.

## Exit gate
Launch record signed; rollout expands only while thresholds hold.
