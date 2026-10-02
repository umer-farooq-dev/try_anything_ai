# ADR-021: Pilot category order (D-01)

- **Status:** ACCEPTED — Option A order, all categories share one foundation (founder, 2026-10-02, final)
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
Roadmap default is accessory-first (glasses live AR before dress VTON). Some target markets may prefer clothing-first.

## Decision
Option A (default): phases 0→1→2→3→4→5→6→7→8→9→10→11→12.
Option B (clothing-first): 0→1→2→3→4→5→8→6→7→9→10→11→12.
Architecture supports both; decision taken at Phase 0 gate from Spike B results and founder market view.
Claude Code must not start Phase 6 or 8 until this ADR is ACCEPTED.

2026-10-02: the founder first chose clothing-first, then the same day decided to build every category on one shared
foundation ("aik sath sb bnain": watches, shoes, handbags, clothes, glasses, earrings, jewelry): Phase 6 now (one
self-hosted gpu_service with bg-remove, image-to-3D and VTON endpoints, one job pipeline, bulk generation per
brand/category in the console), then Phase 7 (live AR in the browser: MediaPipe + three.js), then Phase 8 (dress
VTON). Everything runs on our own servers with open-source models (OQ-4); nothing calls a third-party AI API.

## Consequences
Either order keeps all gates.

## Alternatives considered
—
