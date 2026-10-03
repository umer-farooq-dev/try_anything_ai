# Phase 11 — evidence and gate record

| Field | Value |
|---|---|
| Decision | Automated items PASS; **GO pending** the MANUAL items (founder reviews one real brand report; takedown drill within 24 h) and the PDF decision (OQ-13) |
| Reviewed by | Claude Code, 2026-10-03 |

## Exit gate (phase-11.md)
| Gate item | Result |
|---|---|
| One report generated | PASS in tests; a real brand's report needs real traffic (MANUAL, pending-manual #15) |
| One source migrated and reconciled | PASS in tests (`test_P11_T05_…`); a real brand needs its API (pending-manual #16) |
| Takedown drill passed | MANUAL (pending-manual #17); the Takedowns board shows requested → done against the 24 h target |

## Acceptance criteria → tests (`apps/partners/tests/test_partners.py`)
| Criterion | Test |
|---|---|
| Report: no user ids, emails, or counts < 20 | `test_P11_T02_report_is_aggregate_only_and_suppresses_small_counts` |
| Migration: public ids unchanged, favorites/looks intact, zero duplicates, unmatched listed | `test_P11_T05_migration_keeps_ids_favorites_and_creates_no_duplicates` |
| Agreement ended → media_display rights revoked | `test_P11_agreement_end_revokes_media_rights_once` |
| MANUAL: founder reviews one report; takedown drill within 24 h | pending-manual #15, #17 |

Other checks: demo link signed / tampered / expired / ended partner (`test_P11_T04_…`), console pages, report
export in `exports` with a signed link only.

## Found and fixed on the way
- A migrated brand's new API source had no category mappings, so new items could not be placed: the migration
  now copies the old source's mappings.
