# ADR-019: English UI, RTL-ready, PKR default

- **Status:** SUPERSEDED by [ADR-025](ADR-025-global-localization.md) — kept as history; do not implement
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
Pakistan-first market, Urdu later.

## Decision
- next-intl with `en` now; all UI strings in message files; layout uses CSS logical properties (RTL-ready).
- Display currency default PKR; prices shown in the offer's currency (no FX conversion in pilot).
- API returns money as `{"amount":"12999.00","currency":"PKR"}`; timestamps ISO 8601 UTC.

## Consequences
+ Urdu later without refactor.

## Alternatives considered
Hardcoded English strings (rejected).
