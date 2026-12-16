// Pose → garment rig math (P14-T04, ADR-038). No DOM, no three.js: plain arrays, so it is unit-tested in Vitest.
//
// Inputs come from MediaPipe Pose: `points` are normalised image landmarks {x, y, visibility} (0..1, origin top-left,
// NOT mirrored) and `world` are metric landmarks {x, y, z} with the origin between the hips (x right, y down, z: smaller
// = closer to the camera). Output joints are in the render camera's space: x right, y up, z towards the viewer,
// camera at the origin looking down −z, so a three.js PerspectiveCamera with the same vertical FOV and aspect sees
// the joints exactly where the camera picture shows them.

export const JOINTS = {
  nose: 0, leftShoulder: 11, rightShoulder: 12, leftElbow: 13, rightElbow: 14,
  leftWrist: 15, rightWrist: 16, leftHip: 23, rightHip: 24,
};

const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const scale = (a, s) => [a[0] * s, a[1] * s, a[2] * s];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const length = (a) => Math.hypot(a[0], a[1], a[2]);
export const normalize = (a) => scale(a, 1 / (length(a) || 1));
const mid = (a, b) => scale(add(a, b), 0.5);

/** Normalised image point → normalised device coordinates (x right, y up), both −1..1. */
function ndc(p) {
  return [p.x * 2 - 1, 1 - p.y * 2];
}

/**
 * Places the metric skeleton in camera space.
 * Depth: the metric lengths of shoulders, hips and torso compared with their sizes on screen (pinhole camera with
 * vertical FOV `fovDeg` and aspect width/height). The hip centre is then put on its screen position at that depth and
 * every other joint keeps its metric offset from it.
 * @returns {{joints: Record<string, number[]>, depth: number} | null}
 */
export function cameraJoints(points, world, fovDeg, aspect) {
  if (!points || !world) return null;
  const tan = Math.tan((fovDeg * Math.PI) / 360);
  const w = (i) => [world[i].x, -world[i].y, -world[i].z];
  const pairs = [
    [[JOINTS.leftShoulder], [JOINTS.rightShoulder]],
    [[JOINTS.leftHip], [JOINTS.rightHip]],
    [[JOINTS.leftShoulder, JOINTS.rightShoulder], [JOINTS.leftHip, JOINTS.rightHip]],
  ];
  let metric = 0;
  let screen = 0;
  for (const [a, b] of pairs) {
    const wa = a.map(w).reduce(add).map((v) => v / a.length);
    const wb = b.map(w).reduce(add).map((v) => v / b.length);
    const pa = a.map((i) => ndc(points[i])).reduce((s, p) => [s[0] + p[0] / a.length, s[1] + p[1] / a.length], [0, 0]);
    const pb = b.map((i) => ndc(points[i])).reduce((s, p) => [s[0] + p[0] / b.length, s[1] + p[1] / b.length], [0, 0]);
    metric += Math.hypot((wa[0] - wb[0]) / (tan * aspect), (wa[1] - wb[1]) / tan);
    screen += Math.hypot(pa[0] - pb[0], pa[1] - pb[1]);
  }
  if (screen < 1e-4) return null;
  const depth = metric / screen;
  const hip = ndc({ x: (points[JOINTS.leftHip].x + points[JOINTS.rightHip].x) / 2,
                   y: (points[JOINTS.leftHip].y + points[JOINTS.rightHip].y) / 2 });
  const hipCentre = [hip[0] * depth * tan * aspect, hip[1] * depth * tan, -depth];
  const origin = mid(w(JOINTS.leftHip), w(JOINTS.rightHip)); // ≈ 0 by definition, kept for safety
  const joints = {};
  for (const [name, index] of Object.entries(JOINTS)) joints[name] = add(hipCentre, sub(w(index), origin));
  return { joints, depth };
}

/**
 * Torso frame: right = towards the wearer's left side (+x of the garment), up = hips → shoulders, forward = out of the
 * chest. Facing the camera gives forward ≈ +z. Returned as a column-major 3×3 rotation (garment → camera).
 */
export function torsoFrame(j) {
  const right0 = normalize(sub(add(j.leftShoulder, j.leftHip), add(j.rightShoulder, j.rightHip)));
  const up0 = normalize(sub(mid(j.leftShoulder, j.rightShoulder), mid(j.leftHip, j.rightHip)));
  const forward = normalize(cross(right0, up0));
  const up = normalize(cross(forward, right0));
  return { right: right0, up, forward, matrix: [...right0, ...up, ...forward] };
}

/** Rotation that turns unit vector a into unit vector b, as a quaternion [x, y, z, w]. */
export function quatBetween(a, b) {
  const d = dot(a, b);
  if (d < -0.999999) { // opposite: any perpendicular axis
    const axis = normalize(Math.abs(a[0]) < 0.9 ? cross(a, [1, 0, 0]) : cross(a, [0, 1, 0]));
    return [...axis, 0];
  }
  const c = cross(a, b);
  const q = [c[0], c[1], c[2], 1 + d];
  const n = Math.hypot(...q);
  return q.map((v) => v / n);
}

/** Inverse-rotate a vector by a column-major 3×3 rotation (camera → garment space). */
export function toLocal(matrix, v) {
  return [
    matrix[0] * v[0] + matrix[1] * v[1] + matrix[2] * v[2],
    matrix[3] * v[0] + matrix[4] * v[1] + matrix[5] * v[2],
    matrix[6] * v[0] + matrix[7] * v[1] + matrix[8] * v[2],
  ];
}

/**
 * Everything the renderer needs for one frame, or null when the torso is not reliably tracked.
 * `minVisibility` gates shoulders and hips; arms with low visibility are returned as null (the engine keeps the
 * sleeve at its last or rest direction instead of guessing).
 */
export function garmentPose(points, world, { fovDeg, aspect, minVisibility = 0.6, armVisibility = 0.5 }) {
  const torso = [JOINTS.leftShoulder, JOINTS.rightShoulder, JOINTS.leftHip, JOINTS.rightHip];
  if (!points || torso.some((i) => (points[i]?.visibility ?? 0) < minVisibility)) return null;
  const placed = cameraJoints(points, world, fovDeg, aspect);
  if (!placed) return null;
  const j = placed.joints;
  const frame = torsoFrame(j);
  const arm = (shoulder, elbow, wrist) => {
    const ok = (i) => (points[i]?.visibility ?? 0) >= armVisibility;
    return {
      upper: ok(JOINTS[elbow]) ? toLocal(frame.matrix, normalize(sub(j[elbow], j[shoulder]))) : null,
      lower: ok(JOINTS[elbow]) && ok(JOINTS[wrist]) ? toLocal(frame.matrix, normalize(sub(j[wrist], j[elbow]))) : null,
    };
  };
  return {
    depth: placed.depth,
    shoulderCentre: mid(j.leftShoulder, j.rightShoulder),
    shoulderWidth: length(sub(j.leftShoulder, j.rightShoulder)),
    hipWidth: length(sub(j.leftHip, j.rightHip)),
    torsoLength: length(sub(mid(j.leftShoulder, j.rightShoulder), mid(j.leftHip, j.rightHip))),
    frame,
    facingCamera: frame.forward[2] > 0.2 && (points[JOINTS.nose]?.visibility ?? 0) > 0.3,
    left: arm('leftShoulder', 'leftElbow', 'leftWrist'),
    right: arm('rightShoulder', 'rightElbow', 'rightWrist'),
  };
}
