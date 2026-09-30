# ADR-009: Prefixed ULID public identifiers

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
API must not leak integer PKs; IDs must be stable for Flutter and sortable.

## Decision
- Every exposed model has `public_id = CharField(max_length=40, unique=True)` = `<prefix>_<ULID>`.
- Prefixes: usr, gst, brd, cat, prd, var, ofr, med, src, run, ast, asv, agj, pln, plv, prc, sub, inv, ulg, tss,
  upl, job, res, clk, lok, ptn, rpt, evt, dlr, req.
- Integer `id` PK stays internal. Slugs are for URLs only; APIs accept slug where documented.

## Consequences
+ Safe, sortable.

## Alternatives considered
UUIDv4 (rejected: not sortable), raw PK (rejected: enumeration).
