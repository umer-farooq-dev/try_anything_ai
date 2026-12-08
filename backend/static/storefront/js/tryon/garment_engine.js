/** F5 garment geometry primitives.
 *
 * This module deliberately contains no DOM or camera code. A category runner
 * supplies reviewed garment anchors and MediaPipe pose landmarks; the result
 * is a mesh of textured cells plus occlusion polygons for arms/hands. This
 * prevents the old single pasted affine rectangle from being used for launch.
 */

const REQUIRED = [11, 12, 23, 24];

const visible = (points, index, threshold) => (points[index]?.visibility ?? 0) >= threshold;
const mirror = (p, width) => [(1 - p.x) * width, p.y];

export function garmentReadiness(points, threshold = 0.65) {
  const missing = REQUIRED.filter((index) => !visible(points, index, threshold));
  return { ready: missing.length === 0, missing, confidence: missing.length ? 0 : Math.min(...REQUIRED.map((i) => points[i].visibility ?? 0)) };
}

/** Bilinear mesh for the torso. Each cell is rendered with its own affine map. */
export function torsoMesh(points, width, height, fit = {}, rows = 6, cols = 4) {
  if (!garmentReadiness(points, fit.visibility ?? 0.65).ready) return null;
  const leftShoulder = mirror(points[11], width);
  const rightShoulder = mirror(points[12], width);
  const leftHip = mirror(points[23], width);
  const rightHip = mirror(points[24], width);
  const neck = fit.neck ?? 0.16;
  const top = [
    [leftShoulder[0], leftShoulder[1] + (leftHip[1] - leftShoulder[1]) * neck],
    [rightShoulder[0], rightShoulder[1] + (rightHip[1] - rightShoulder[1]) * neck],
  ];
  const bottom = [
    [leftHip[0], leftHip[1] * (fit.length ?? 1)],
    [rightHip[0], rightHip[1] * (fit.length ?? 1)],
  ];
  const at = (u, v) => {
    const x = top[0][0] + (top[1][0] - top[0][0]) * u;
    const y = top[0][1] + (top[1][1] - top[0][1]) * u;
    const bx = bottom[0][0] + (bottom[1][0] - bottom[0][0]) * u;
    const by = bottom[0][1] + (bottom[1][1] - bottom[0][1]) * u;
    return [x + (bx - x) * v, y + (by - y) * v];
  };
  const cells = [];
  for (let row = 0; row < rows; row += 1) for (let col = 0; col < cols; col += 1) {
    const u0 = col / cols; const u1 = (col + 1) / cols;
    const v0 = row / rows; const v1 = (row + 1) / rows;
    cells.push({ source: [[u0, v0], [u1, v0], [u1, v1], [u0, v1]], target: [at(u0, v0), at(u1, v0), at(u1, v1), at(u0, v1)] });
  }
  return { rows, cols, cells, confidence: garmentReadiness(points, fit.visibility ?? 0.65).confidence };
}

/** Camera-over-garment regions: arms must be composited above sleeves/torso. */
export function occlusionPolygons(points, width, height, threshold = 0.65) {
  const arm = (shoulder, elbow, wrist) => [shoulder, elbow, wrist].every((i) => visible(points, i, threshold))
    ? [mirror(points[shoulder], width), mirror(points[elbow], width), mirror(points[wrist], width)] : null;
  return [arm(11, 13, 15), arm(12, 14, 16)].filter(Boolean);
}

export function depthPlan({ arms = [], body = true } = {}) {
  return [
    ...(body ? [{ layer: 'garment', order: 10 }] : []),
    ...arms.map((polygon, index) => ({ layer: 'camera-occluder', order: 20 + index, polygon })),
  ];
}
