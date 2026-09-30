# Phase 11 — Brand Partner Program & scraping-to-API migration

| Field | Value |
|---|---|
| Release | R2 |
| Effort | 2–3 weeks |
| Depends on | Phase 10 |
| Docs to read | 04 §12, 05 §2.13, 06 (partner, source), 07 F10 |

## Goal
Support the partnership strategy: aggregate brand reports, demo links, partner asset intake, and migrating a brand from scraping to its official API without breaking IDs.

## Out of scope
- Brand self-serve logins (deferred).

## Tasks
| ID | Task |
|---|---|
| P11-T01 | Models BrandPartner, PartnerAgreement, BrandReport + Partner Manager control screens |
| P11-T02 | Report generator: metrics JSON `{period, views, pdp_views, tryon_starts, tryon_renders, vton_results, saves, outbound_clicks, conversions, top_products[10], top_colors[5], device_mix}` from aggregates only; min cohort 20 (suppress smaller counts) |
| P11-T03 | Report export (HTML → PDF) to `exports` bucket, signed link |
| P11-T04 | Demo link: signed, expiring URL to a curated brand showcase page (no login) |
| P11-T05 | Source migration service: map old `source_variant_id` → new via GTIN/SKU/URL, create new source PARTNER_API, re-point Variants/Offers, set old `migrated_to` + DISABLED, keep product/variant public IDs |
| P11-T06 | Partner asset intake → Asset Factory external upload path |
| P11-T07 | Agreement expiry alerts; takedown SLA dashboard |

## Acceptance criteria (Given / When / Then → automated test per line unless marked MANUAL)
- Given report generation, then no field contains user IDs, emails, or counts < 20 (suppressed as "<20").
- Given migration, then all product/variant public_ids unchanged, favorites/looks intact, zero duplicates, unmatched records listed for manual review.
- Given agreement ended, then media_display rights revoked flow triggers per policy.
- MANUAL: one brand report reviewed by founder; takedown drill within 24 h.

## Exit gate
One report generated; one source migrated and reconciled; takedown drill passed.
