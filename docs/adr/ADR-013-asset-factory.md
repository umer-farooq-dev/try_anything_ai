# ADR-013: AI 3D Asset Factory with mandatory human approval

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
Founder wants photos → 3D automatically; models produce drafts with scale/thin-part/logo errors.

## Decision
- Pipeline: select image → background removal (rembg) → TRELLIS.2 draft (gpu-3d) → scale using
  `ProductDimension` → category template (glasses: generated front + template temples) → validate (trimesh,
  pygltflib) → optimize (gltf-transform: meshopt/draco, KTX2 after compat test; LOD high/low) → thumbnails →
  `AUTO_VALIDATED` → human review → `HUMAN_APPROVED` → `PUBLISHED`.
- One state machine (`06-state-machines.md`). Published versions immutable; rollback moves `active_version`.
- Licence registry entry required for every generator version (model, checksum, licence).
- Hunyuan3D allowed only in `spikes/` (territory licence).

## Notes (2026-10-02, Phase 6)
- Optimisation runs in Python on the worker (trimesh + fast-simplification + Pillow): decimation to the console's
  triangle budgets, texture limits, LOD GLBs, headless thumbnails. gltf-transform meshopt/Draco and KTX2 are a
  later step behind a flag once device compatibility is tested.
- Models run on our own server (OQ-4 self-hosted); category rules and every limit are console data.

## Consequences
+ Scales asset creation with quality control. - Reviewer time is a real cost.

## Alternatives considered
Auto-publish (rejected), artist-only (rejected: slow/expensive).
