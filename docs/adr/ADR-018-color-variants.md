# ADR-018: Color variants via material swap

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
Separate GLB per color is expensive; users switch colors live.

## Decision
- One `AssetVersion` per shape; `MaterialVariant` rows map `Variant` → material overrides (base color,
  texture key, roughness/metalness).
- Frontend swaps materials in place (<300 ms). New GLB only when geometry differs.

## Consequences
+ Cheap, fast switching.

## Alternatives considered
GLB per color (rejected).
