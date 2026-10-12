import { describe, expect, it } from 'vitest';
import { depthPlan, garmentReadiness, occlusionPolygons, torsoMesh } from '../../backend/static/storefront/js/tryon/garment_engine.js';

const points = Array.from({ length: 33 }, () => ({ x: 0.5, y: 0.5, visibility: 0.95 }));
points[11] = { x: 0.65, y: 0.3, visibility: 0.95 }; points[12] = { x: 0.35, y: 0.3, visibility: 0.95 };
points[13] = { x: 0.7, y: 0.45, visibility: 0.95 }; points[14] = { x: 0.3, y: 0.45, visibility: 0.95 };
points[15] = { x: 0.72, y: 0.6, visibility: 0.95 }; points[16] = { x: 0.28, y: 0.6, visibility: 0.95 };
points[23] = { x: 0.6, y: 0.65, visibility: 0.95 }; points[24] = { x: 0.4, y: 0.65, visibility: 0.95 };

describe('F5 garment engine', () => {
  it('requires both shoulders and hips before drawing', () => {
    expect(garmentReadiness(points).ready).toBe(true);
    expect(garmentReadiness(points.map((p, i) => i === 23 ? { ...p, visibility: 0 } : p)).ready).toBe(false);
  });
  it('creates a deformable torso mesh instead of one poster affine', () => {
    const mesh = torsoMesh(points, 1000, 1000);
    expect(mesh.cells).toHaveLength(24);
    expect(mesh.cells[0].target).toHaveLength(4);
  });
  it('returns arm camera occluders and deterministic depth order', () => {
    const arms = occlusionPolygons(points, 1000, 1000);
    expect(arms).toHaveLength(2);
    const plan = depthPlan({ arms });
    expect(plan[0]).toMatchObject({ layer: 'garment', order: 10 });
    expect(plan[1]).toMatchObject({ layer: 'camera-occluder', order: 20 });
  });
});
