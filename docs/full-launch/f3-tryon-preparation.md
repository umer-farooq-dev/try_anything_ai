# F3 — TryOnPreparation and asset readiness

Status: IMPLEMENTED IN CODE. This phase extends the existing Assets/Try-On factory; it does not create a second
asset pipeline or hardcode category behavior.

## Delivered

- Existing database `KindProfile` remains the source of truth for category mode, anchor, scale and occluder.
- Existing `AssetSettings` remains the source of truth for validation limits and auto-publish policy.
- `prepare_product()` resolves the stored profile and queues an idempotent existing `AssetGenerationJob`.
- `prepare_catalog()` orchestrates published products using enabled database profiles; the existing nightly
  `assets.auto_select` now uses this preparation path.
- New `assets.prepare_catalog` task exposes the same orchestration for operators/Beat without duplicate logic.
- Existing `TryOnAsset`/`AssetVersion` lifecycle remains the state machine: missing → generating → in review/live,
  with rejected and retired versions preserved.
- Existing Rizz asset review/publish/rollback screens remain the approval gate.
- `tryon-config` now reports preparation reasons when no live asset exists, so web and Flutter can explain why a
  product is not ready instead of showing a broken camera.

## No-hardcoding invariant

No category, dimension, anchor, model, quality limit or publish decision is embedded in the storefront. Operators
configure those values through Rizz `KindProfile`, `AssetSettings` and model registry screens.

## Evidence

- Asset factory and 2D tests cover preparation, validation, rejection, auto-publish, review and fallback.
- Run the focused suite in the controlled PostgreSQL/Redis environment before marking the operational gate green.
