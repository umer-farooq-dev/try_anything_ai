import { describe, expect, it } from 'vitest';
import { composeOcclusionMasks, detectCapabilities, FpsWindow, validateManifest } from '../../backend/static/storefront/js/tryon/runtime.js';

describe('F4 shared runtime', () => {
  it('returns deterministic capability tiers without browser globals', () => {
    const result = detectCapabilities({ navigator: { deviceMemory: 8, hardwareConcurrency: 8 } });
    expect(result).toMatchObject({ supported: false, tier: 'HIGH', reason: 'UNSUPPORTED_DEVICE' });
  });
  it('validates the database try-on manifest', () => {
    expect(validateManifest({ mode: 'LIVE_3D', tracker: 'pose', asset_version: 'v1' }).mode).toBe('LIVE_3D');
    expect(() => validateManifest({ mode: 'LIVE_3D', tracker: 'unknown', asset_version: 'v1' })).toThrow();
  });
  it('orders only supplied occlusion masks', () => {
    expect(composeOcclusionMasks([{ id: 'hair', order: 3 }, null, { id: 'body', order: 1 }]).map((x) => x.id)).toEqual(['body', 'hair']);
  });
  it('keeps a bounded one-second FPS window', () => {
    const fps = new FpsWindow();
    [0, 100, 200, 1300].forEach((time) => fps.mark(time));
    expect(fps.frames).toEqual([1300]);
  });
});
