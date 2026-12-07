// P13-T01 (ADR-032): garment layer cut-out, anchors and placement on the body.
import { describe, expect, it } from 'vitest';

import { affine, anchors, cutout, placement } from '../../backend/static/storefront/js/tryon/garment.js';

/** A 40×40 light backdrop with a dark T-shirt: torso columns 12..27, rows 8..35, sleeves out to 4 and 35. */
function picture() {
  const data = new Uint8ClampedArray(40 * 40 * 4).fill(230);
  const paint = (x, y) => data.set([60, 60, 60, 255], (y * 40 + x) * 4);
  for (let y = 8; y < 36; y += 1) for (let x = 12; x < 28; x += 1) paint(x, y);
  for (let y = 9; y < 16; y += 1) for (let x = 4; x < 12; x += 1) { paint(x, y); paint(79 - x - 40, y); }
  return data;
}

function body({ elbowsDown = true } = {}) {
  const points = Array.from({ length: 33 }, () => ({ x: 0.5, y: 0.5, visibility: 0.9 }));
  points[0] = { x: 0.5, y: 0.1, visibility: 0.9 };
  points[11] = { x: 0.6, y: 0.3, visibility: 0.9 }; // left shoulder: screen left in the mirror
  points[12] = { x: 0.4, y: 0.3, visibility: 0.9 };
  points[13] = elbowsDown ? { x: 0.62, y: 0.45, visibility: 0.9 } : { x: 0.75, y: 0.3, visibility: 0.9 };
  points[14] = elbowsDown ? { x: 0.38, y: 0.45, visibility: 0.9 } : { x: 0.25, y: 0.3, visibility: 0.9 };
  points[23] = { x: 0.58, y: 0.6, visibility: 0.9 };
  points[24] = { x: 0.42, y: 0.6, visibility: 0.9 };
  return points;
}

const apply = (m, [x, y]) => [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]];
const FIT = { width: 1, length: 1, neck: 0.2, visibility: 0.5 };

describe('garment layer', () => {
  it('makes the backdrop transparent and keeps the garment', () => {
    const data = picture();
    cutout(data, 40, 40, 40);
    expect(data[3]).toBe(0);
    expect(data[(20 * 40 + 20) * 4 + 3]).toBe(255);
  });

  it('finds the torso edges, collar, hem and both sleeves', () => {
    const data = picture();
    cutout(data, 40, 40, 40);
    const a = anchors(data, 40, 40);
    expect([a.left[0], a.right[0]]).toEqual([13, 26]); // the 1-pixel edge fringe is dropped
    expect(a.sleeves.left.armpit).toEqual([13, 15]);
    expect(a.collar[1]).toBe(9);
    expect(a.hem[1]).toBe(34);
    expect(a.sleeves.left.end[0][0]).toBeLessThan(7);
    expect(a.sleeves.left.top).toEqual([13, 10]);
    expect(a.sleeves.right.end[0][0]).toBeGreaterThan(30);
  });

  it('maps three points exactly', () => {
    const m = affine([[0, 0], [10, 0], [5, 10]], [[100, 50], [140, 60], [115, 100]]);
    expect(apply(m, [5, 10])[0]).toBeCloseTo(115);
    expect(apply(m, [5, 10])[1]).toBeCloseTo(100);
  });

  it('keeps prints readable, puts the collar on the neck and turns sleeves with the arms', () => {
    const data = picture();
    cutout(data, 40, 40, 40);
    const layer = anchors(data, 40, 40);
    const pieces = placement(body(), 100, 100, FIT, layer);
    const [left, torso] = [pieces[0], pieces.at(-1)];
    expect(apply(torso.matrix, layer.left)[0]).toBeLessThan(apply(torso.matrix, layer.right)[0]); // not mirrored
    expect(apply(torso.matrix, layer.collar)[1]).toBeCloseTo(30 - 20 * 0.2); // 20% from shoulders to nose
    const down = apply(left.matrix, layer.sleeves.left.end[0]);
    const [raised] = placement(body({ elbowsDown: false }), 100, 100, FIT, layer);
    const up = apply(raised.matrix, layer.sleeves.left.end[0]);
    expect(down[1]).toBeGreaterThan(up[1]); // arm down → sleeve tip lower
  });

  it('hides the garment when the hips are not seen', () => {
    const data = picture();
    cutout(data, 40, 40, 40);
    const points = body();
    points[23].visibility = 0.1;
    expect(placement(points, 100, 100, FIT, anchors(data, 40, 40))).toBeNull();
  });
});
