# ADR-028: Catalog governance — last-good rollback, duplicate merge, catalog alerts

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah), on the recommendation of the P1-T12 Codex audit (decision D-B)

## Context
The Phase 3 exit gate requires "last-good rollback demonstrated". Multi-source catalogs also produce duplicate
products and bad feeds (sudden price spikes, half-empty catalogs). The Codex code prototyped all three; the data
model had no place for them.

## Decision
- **Last-good rollback:** after every SUCCEEDED run, `ingestion` stores an `ImportSnapshot` of the source's
  catalog state (per product: status; per offer: amount, currency, in_stock, is_stale). Service
  `ingestion.services.rollback_to_snapshot(*, source, snapshot, actor)` restores that state in one transaction,
  records an ImportRun of kind ROLLBACK and an AuditEvent. Only the latest 10 snapshots per source are kept.
- **Duplicate merge:** the import pipeline and a nightly task create `DuplicateCandidate` rows (same GTIN, same
  SKU+brand, or near-identical title + primary image hash within a brand). Staff merge or dismiss them in the
  control console. Merge moves variants, offers, media, favorites and look items to the primary product, sets
  the duplicate `ARCHIVED` with `merged_into` = primary, and keeps the duplicate's `public_id`/slug resolvable
  (the web 301s and the API 404s with `details.merged_into`). Merging is never automatic.
- **Catalog alerts:** after each run, `CatalogAlert` rows are created when an offer price changes by more than
  `MerchantSource.price_change_alert_percent`, the source's live product count drops by more than
  `catalog_drop_alert_percent`, a source is auto-paused, or it goes stale. Thresholds are per source and edited
  in the control console. Alerts are acknowledged by staff; a PRICE_SPIKE holds that offer (`is_stale=true`)
  until it is acknowledged.
- All three live in the control console (ADR-023) and follow the layering in `13` §2.

## Consequences
+ Bad imports are recoverable; duplicates don't split favorites/analytics; staff see feed problems early.
- More review work for Product Admins.

## Alternatives considered
Full per-row history tables (rejected: heavy; snapshots cover rollback). Automatic merge (rejected: wrong
merges corrupt favorites and affiliate stats).
