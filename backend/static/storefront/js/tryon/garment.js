// Live dress try-on (ADR-032, P13-T01 prototype): turn a clean product picture into a garment layer and place it on
// the body. The layer is cut into pieces (torso + one per sleeve) so each sleeve follows its own arm. Pure
// functions so they can be unit-tested; the page (dress.js) owns the camera and the canvas.

const NOSE = 0;
const SHOULDERS = [11, 12];
const ELBOWS = [13, 14];
const HIPS = [23, 24];

/**
 * Background removal for clean product pictures (plain backdrop): flood-fills from the border every pixel close to
 * the corner colour and makes it transparent. Changes `data` (RGBA) in place.
 * ponytail: plain-backdrop only; on-model pictures need garment segmentation on the batch GPU (P13-T03).
 * @param {Uint8ClampedArray} data
 * @param {number} width
 * @param {number} height
 * @param {number} tolerance  colour distance 0..441
 */
export function cutout(data, width, height, tolerance) {
  const corners = [0, width - 1, (height - 1) * width, height * width - 1];
  const bg = [0, 1, 2].map((c) => corners.reduce((sum, p) => sum + data[p * 4 + c], 0) / 4);
  const near = (p) => Math.hypot(data[p * 4] - bg[0], data[p * 4 + 1] - bg[1], data[p * 4 + 2] - bg[2]) <= tolerance;
  const seen = new Uint8Array(width * height);
  const stack = [];
  for (let x = 0; x < width; x += 1) stack.push(x, (height - 1) * width + x);
  for (let y = 0; y < height; y += 1) stack.push(y * width, y * width + width - 1);
  while (stack.length) {
    const p = stack.pop();
    if (seen[p] || !near(p)) continue;
    seen[p] = 1;
    data[p * 4 + 3] = 0;
    const x = p % width;
    if (x > 0) stack.push(p - 1);
    if (x < width - 1) stack.push(p + 1);
    if (p >= width) stack.push(p - width);
    if (p < (height - 1) * width) stack.push(p + width);
  }
  // Drop the 1-pixel fringe of backdrop colour left by JPEG blur along the edge (it shows as a light outline).
  const edge = [];
  for (let p = 0; p < width * height; p += 1) {
    const x = p % width;
    if (!seen[p] && ((x > 0 && seen[p - 1]) || (x < width - 1 && seen[p + 1]) || seen[p - width] || seen[p + width])) {
      edge.push(p);
    }
  }
  for (const p of edge) data[p * 4 + 3] = 0;
}

/**
 * Anchor points of a top from its transparency (image pixels): the torso edges measured near the hem (below the
 * sleeves), the shoulder line a little under the collar, the collar top, the hem centre, and for each sleeve its
 * armhole (top and armpit points on the side seam) and the two corners of its outer end. A sleeve narrower than 4% of the picture is ignored
 * (sleeveless tops, dresses).
 * @param {Uint8ClampedArray} data  RGBA after cutout
 * @param {number} width
 * @param {number} height
 */
export function anchors(data, width, height) {
  const solid = (x, y) => data[(y * width + x) * 4 + 3] > 0;
  let top = -1;
  let bottom = -1;
  for (let y = 0; y < height && top < 0; y += 1) for (let x = 0; x < width; x += 1) if (solid(x, y)) { top = y; break; }
  for (let y = height - 1; y >= 0 && bottom < 0; y -= 1) for (let x = 0; x < width; x += 1) if (solid(x, y)) { bottom = y; break; }
  if (top < 0 || bottom - top < 10) return null;
  const row = Math.round(bottom - (bottom - top) * 0.08);
  let x0 = 0;
  let x1 = width - 1;
  while (x0 < width && !solid(x0, row)) x0 += 1;
  while (x1 > x0 && !solid(x1, row)) x1 -= 1;
  const outermost = (y, step) => { // first solid column of a row seen from the left (-1) or right (1) side
    for (let i = 0; i < width; i += 1) {
      const x = step < 0 ? i : width - 1 - i;
      if (solid(x, y)) return x;
    }
    return -1;
  };
  // A sleeve: walking up the side seam from the hem, the armpit is where the outline jumps out by > 3% of the
  // picture; everything above it and outside the seam is the sleeve.
  const sleeve = (step) => {
    const seam = step < 0 ? x0 : x1;
    let armpit = -1;
    for (let y = row; y > top && armpit < 0; y -= 1) {
      const x = outermost(y, step);
      if (x >= 0 && (seam - x) * -step > width * 0.03) armpit = y + 1;
    }
    if (armpit < 0) return null;
    let pivotY = top;
    while (pivotY < armpit && !solid(seam + step * 2, pivotY)) pivotY += 1;
    // The cuff: its top corner is the outermost sleeve pixel (highest on a tie); its bottom corner is the outline
    // point below it that sticks out farthest from the line cuff top → armpit.
    const inSleeve = [];
    for (let y = top; y < armpit; y += 1) {
      for (let x = step < 0 ? 0 : seam + 1; x < (step < 0 ? seam : width); x += 1) if (solid(x, y)) inSleeve.push([x, y]);
    }
    if (inSleeve.length < 4) return null;
    const ring = hull(inSleeve);
    let endTop = ring[0];
    for (const p of ring) {
      const out = (p[0] - endTop[0]) * step;
      if (out > 0 || (out === 0 && p[1] < endTop[1])) endTop = p;
    }
    const pit = [seam, armpit];
    const line = [pit[0] - endTop[0], pit[1] - endTop[1]];
    const span = Math.hypot(...line) || 1;
    let endBottom = null;
    let best = -1;
    for (const p of ring) {
      if (p[1] <= endTop[1]) continue;
      const off = Math.abs((p[0] - endTop[0]) * line[1] - (p[1] - endTop[1]) * line[0]) / span;
      if (off > best) [best, endBottom] = [off, p];
    }
    if (!endBottom || best < span * 0.05) endBottom = [(endTop[0] + pit[0]) / 2, (endTop[1] + pit[1]) / 2];
    if (!endTop || Math.hypot(endBottom[0] - endTop[0], endBottom[1] - endTop[1]) < 2) return null;
    return { top: [seam, pivotY], armpit: [seam, armpit], end: [endTop, endBottom] };
  };
  const shoulderY = top + (bottom - top) * 0.1;
  const sleeves = { left: sleeve(-1), right: sleeve(1) };
  const torso = [[x0 - 1, 0], [x1 + 1, 0], [x1 + 1, height], [x0 - 1, height]];
  return {
    left: [x0, shoulderY], right: [x1, shoulderY], hem: [(x0 + x1) / 2, bottom], collar: [(x0 + x1) / 2, top],
    torso, size: [width, height], sleeves,
  };
}

/** Convex hull (monotone chain) of integer points. */
function hull(points) {
  const sorted = [...points].sort((p, q) => p[0] - q[0] || p[1] - q[1]);
  const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const half = (list) => {
    const out = [];
    for (const p of list) {
      while (out.length >= 2 && cross(out[out.length - 2], out[out.length - 1], p) <= 0) out.pop();
      out.push(p);
    }
    return out.slice(0, -1);
  };
  return [...half(sorted), ...half(sorted.reverse())];
}

/**
 * The canvas transform [a, b, c, d, e, f] that maps three image points onto three screen points.
 * @param {number[][]} from  [[x, y] × 3]
 * @param {number[][]} to    [[x, y] × 3]
 */
export function affine(from, to) {
  const [[x0, y0], [x1, y1], [x2, y2]] = from;
  const det = x0 * (y1 - y2) - y0 * (x1 - x2) + (x1 * y2 - x2 * y1);
  if (Math.abs(det) < 1e-9) return null;
  const solve = (v0, v1, v2) => [
    (v0 * (y1 - y2) - y0 * (v1 - v2) + (v1 * y2 - v2 * y1)) / det,
    (x0 * (v1 - v2) - v0 * (x1 - x2) + (x1 * v2 - x2 * v1)) / det,
    (x0 * (y1 * v2 - y2 * v1) - y0 * (x1 * v2 - x2 * v1) + v0 * (x1 * y2 - x2 * y1)) / det,
  ];
  const [a, c, e] = solve(to[0][0], to[1][0], to[2][0]);
  const [b, d, f] = solve(to[0][1], to[1][1], to[2][1]);
  return [a, b, c, d, e, f];
}

/** @param {number[]} m @param {number[]} p */
const apply = (m, [x, y]) => [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]];

const minus = (p, q) => [p[0] - q[0], p[1] - q[1]];

/** A triangle grown 3% around its centre so neighbouring pieces overlap and leave no hairline gap. */
function grow(points) {
  const c = [0, 1].map((i) => points.reduce((sum, p) => sum + p[i], 0) / points.length);
  return points.map((p) => [c[0] + (p[0] - c[0]) * 1.03, c[1] + (p[1] - c[1]) * 1.03]);
}

/**
 * Where each piece of the garment goes on a mirrored screen, from normalised pose landmarks: a list of
 * {clip: polygon in picture pixels, matrix} drawn in order, or null when the shoulders or hips are not seen.
 * The picture is not flipped, so prints read correctly (like Snapchat); its left goes on the screen's left, which
 * in a mirror is the wearer's left (11). The collar sits on the neck: `fit.neck` of the way from the shoulder line
 * to the nose. Each sleeve is bent (two triangles): its armhole stays on the torso, its end goes across the upper
 * arm at the sleeve's length from the shoulder, towards the elbow. Sleeves are drawn first, under the torso.
 * @param {{x: number, y: number, visibility: number}[]} points
 * @param {number} w  screen width
 * @param {number} h  screen height
 * @param {{width: number, length: number, neck: number, visibility: number}} fit
 * @param {ReturnType<typeof anchors>} layer
 */
export function placement(points, w, h, fit, layer) {
  const seen = (i) => (points[i]?.visibility ?? 0) >= fit.visibility;
  if (![...SHOULDERS, ...HIPS].every(seen)) return null;
  const at = (i) => [(1 - points[i].x) * w, points[i].y * h];
  const [ls, rs, lh, rh] = [at(11), at(12), at(23), at(24)];
  const mid = [(ls[0] + rs[0]) / 2, (ls[1] + rs[1]) / 2];
  const hip = [(lh[0] + rh[0]) / 2, (lh[1] + rh[1]) / 2];
  const down = [hip[0] - mid[0], hip[1] - mid[1]];
  const out = (p) => [mid[0] + (p[0] - mid[0]) * fit.width, mid[1] + (p[1] - mid[1]) * fit.width];
  const torso = affine([layer.left, layer.right, layer.hem], [out(ls), out(rs),
    [mid[0] + down[0] * fit.length, mid[1] + down[1] * fit.length]]);
  if (!torso) return null;
  // Slide along the body so the collar top lands on the neck (above the shoulder line, towards the nose).
  const unit = Math.hypot(...down) || 1;
  const axis = [down[0] / unit, down[1] / unit];
  const neck = seen(NOSE)
    ? [mid[0] + (at(NOSE)[0] - mid[0]) * fit.neck, mid[1] + (at(NOSE)[1] - mid[1]) * fit.neck]
    : mid;
  const collar = apply(torso, layer.collar);
  const shift = (neck[0] - collar[0]) * axis[0] + (neck[1] - collar[1]) * axis[1];
  torso[4] += axis[0] * shift;
  torso[5] += axis[1] * shift;
  const pieces = [];
  for (const [side, shoulder, elbow] of [['left', SHOULDERS[0], ELBOWS[0]], ['right', SHOULDERS[1], ELBOWS[1]]]) {
    const sleeve = layer.sleeves[side];
    if (!sleeve) continue;
    const { top, armpit, end: [endTop, endBottom] } = sleeve;
    // The armhole stays sewn to the torso; the sleeve end moves to its place along the upper arm, across the arm.
    let to = [endTop, endBottom].map((p) => apply(torso, p));
    if (seen(elbow)) {
      const [t0, t1] = to;
      const middle = (p, q) => [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2];
      const length = Math.hypot(...minus(middle(t0, t1), middle(apply(torso, top), apply(torso, armpit))));
      const half = Math.hypot(...minus(t0, t1)) / 2;
      const arm = minus(at(elbow), at(shoulder));
      const dir = arm.map((v) => v / (Math.hypot(...arm) || 1));
      const centre = [at(shoulder)[0] + dir[0] * length, at(shoulder)[1] + dir[1] * length];
      const outward = side === 'left' ? [dir[1], -dir[0]] : [-dir[1], dir[0]]; // the sleeve's top edge side
      to = [[centre[0] + outward[0] * half, centre[1] + outward[1] * half],
        [centre[0] - outward[0] * half, centre[1] - outward[1] * half]];
    }
    const [a, b] = [apply(torso, top), apply(torso, armpit)];
    for (const [from, dest] of [[[top, endTop, endBottom], [a, to[0], to[1]]], [[top, endBottom, armpit], [a, to[1], b]]]) {
      const matrix = affine(from, dest);
      if (matrix) pieces.push({ clip: grow(from), matrix });
    }
  }
  pieces.push({ clip: layer.torso, matrix: torso });
  return pieces;
}
