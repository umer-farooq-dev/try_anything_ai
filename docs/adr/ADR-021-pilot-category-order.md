# ADR-021: Pilot category order (D-01)

- **Status:** PROPOSED — OPEN
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
Roadmap default is accessory-first (glasses live AR before dress VTON). Some target markets may prefer clothing-first.

## Decision
Option A (default): phases 0→1→2→3→4→5→6→7→8→9→10→11→12.
Option B (clothing-first): 0→1→2→3→4→5→8→6→7→9→10→11→12.
Architecture supports both; decision taken at Phase 0 gate from Spike B results and founder market view.
Claude Code must not start Phase 6 or 8 until this ADR is ACCEPTED.

## Consequences
Either order keeps all gates.

## Alternatives considered
—
