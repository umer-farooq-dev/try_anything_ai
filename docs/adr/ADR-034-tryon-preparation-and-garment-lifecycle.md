# ADR-034: Governed TryOnPreparation and GarmentLayer lifecycle

- **Status:** PROPOSED (F0; founder approval required)
- **Date:** 2026-10-12
- **Deciders:** Founder review pending

## Context

The current ADR-032 prototype can cut a clean product image and place it with an affine canvas transform,
but it has no governed preparation record, body segmentation, depth composition or immutable garment bundle.
Catalog publication and live Try-On publication must not be the same state.

## Proposal

Add TryOnPreparation and GarmentLayer/GarmentLayerVersion records. Preparation chooses the approved
category plugin, mode, rights evidence, calibration, occlusion profile and asset manifest. It is triggered
after catalog readiness and reconciled by a scheduled task. Each blocker has a code, retry history and
owner. A public Try On action requires a published, reviewed immutable bundle.

The first clothing implementation remains on-device: pose plus person/part segmentation, mesh deformation,
depth zones and body/arm/hand/hair occlusion. The existing affine prototype remains staff-only until its
replacement passes the visual and device gate.

## Consequences

Preparation work happens once per product/variant instead of once per shopper. Asset review and rights
evidence become mandatory. This requires migrations, queues, review UI, runtime manifest changes and new
visual acceptance recordings.
