// Category plugins (docs/08 §5.1): tracker result + calibration → where each 3D model instance sits, in camera
// space (metres, +Y up, camera looking down −Z — the same frame as three.js). Pure maths, no DOM, unit-tested.
//
// Face: MediaPipe's facial transformation matrix maps the canonical face model (centimetres) into camera space.
// Hand: world landmarks give the hand's metric shape; its distance comes from that shape's size in the picture.

/** @typedef {{position: number[], quaternion: number[], scale: number}} Pose */
/** @typedef {{anchor: string, offset_m?: number[], rotation_deg?: number[], scale_factor?: number}} Calibration */
/**
 * @typedef {Object} LiveSettings
 * @property {Object<string, number[]>} anchor_points_mm
 * @property {number} camera_fov_deg
 */

// --- small vector / quaternion helpers

/** @param {number[]} a @param {number[]} b */
const add = (a, b) => a.map((v, i) => v + b[i]);
/** @param {number[]} a @param {number[]} b */
const sub = (a, b) => a.map((v, i) => v - b[i]);
/** @param {number[]} a @param {number} s */
const scale = (a, s) => a.map((v) => v * s);
/** @param {number[]} a @param {number[]} b */
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
/** @param {number[]} a */
const normalize = (a) => scale(a, 1 / (Math.hypot(...a) || 1));
/** @param {number[]} a @param {number[]} b @param {number} t */
const lerp = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t);

/** Quaternion [x, y, z, w] from orthonormal basis columns. @param {number[]} x @param {number[]} y @param {number[]} z */
export function quatFromBasis(x, y, z) {
  const [m00, m10, m20] = x;
  const [m01, m11, m21] = y;
  const [m02, m12, m22] = z;
  const trace = m00 + m11 + m22;
  if (trace > 0) {
    const s = 0.5 / Math.sqrt(trace + 1);
    return [(m21 - m12) * s, (m02 - m20) * s, (m10 - m01) * s, 0.25 / s];
  }
  if (m00 > m11 && m00 > m22) {
    const s = 2 * Math.sqrt(1 + m00 - m11 - m22);
    return [0.25 * s, (m01 + m10) / s, (m02 + m20) / s, (m21 - m12) / s];
  }
  if (m11 > m22) {
    const s = 2 * Math.sqrt(1 + m11 - m00 - m22);
    return [(m01 + m10) / s, 0.25 * s, (m12 + m21) / s, (m02 - m20) / s];
  }
  const s = 2 * Math.sqrt(1 + m22 - m00 - m11);
  return [(m02 + m20) / s, (m12 + m21) / s, 0.25 * s, (m10 - m01) / s];
}

/** @param {number[]} a @param {number[]} b Hamilton product a·b */
export function quatMultiply(a, b) {
  const [ax, ay, az, aw] = a;
  const [bx, by, bz, bw] = b;
  return [
    aw * bx + ax * bw + ay * bz - az * by,
    aw * by - ax * bz + ay * bw + az * bx,
    aw * bz + ax * by - ay * bx + az * bw,
    aw * bw - ax * bx - ay * by - az * bz,
  ];
}

/** @param {number[]} q @param {number[]} v rotate v by q */
export function rotate(q, v) {
  const [x, y, z, w] = q;
  const t = scale(cross([x, y, z], v), 2);
  return add(add(v, scale(t, w)), cross([x, y, z], t));
}

/** Euler degrees (XYZ order, like three.js) → quaternion. @param {number[]} deg */
export function quatFromEuler(deg = [0, 0, 0]) {
  const [x, y, z] = deg.map((d) => (d * Math.PI) / 360);
  const [cx, cy, cz, sx, sy, sz] = [Math.cos(x), Math.cos(y), Math.cos(z), Math.sin(x), Math.sin(y), Math.sin(z)];
  return [
    sx * cy * cz + cx * sy * sz,
    cx * sy * cz - sx * cy * sz,
    cx * cy * sz + sx * sy * cz,
    cx * cy * cz - sx * sy * sz,
  ];
}

/** Applies the per-asset calibration (offset in the anchor's frame, extra rotation, scale factor). */
function calibrated(position, quaternion, calibration) {
  const offset = calibration.offset_m ?? [0, 0, 0];
  return {
    position: add(position, rotate(quaternion, offset)),
    quaternion: quatMultiply(quaternion, quatFromEuler(calibration.rotation_deg)),
    scale: calibration.scale_factor ?? 1,
  };
}

// --- face

/**
 * Head pose from a column-major 4×4 facial transformation matrix (canonical face cm → camera cm).
 * @param {number[]} m
 * @returns {{quaternion: number[], toCamera: (pointMm: number[]) => number[]}}
 */
export function headPose(m) {
  const columns = [0, 1, 2].map((c) => [m[c * 4], m[c * 4 + 1], m[c * 4 + 2]]);
  const quaternion = quatFromBasis(...columns.map(normalize));
  const toCamera = (pointMm) => {
    const cm = scale(pointMm, 0.1);
    const out = [0, 1, 2].map((r) => m[r] * cm[0] + m[4 + r] * cm[1] + m[8 + r] * cm[2] + m[12 + r]);
    return scale(out, 0.01); // cm → m
  };
  return { quaternion, toCamera };
}

/** @param {string[]} anchors */
function facePlugin(anchors) {
  /**
   * @param {{matrix: number[]}} input
   * @param {Calibration} calibration
   * @param {LiveSettings} live
   * @returns {Pose[]|null}
   */
  return ({ matrix }, calibration, live) => {
    if (!matrix) return null;
    const head = headPose(matrix);
    // Head turn (yaw) from where the face points: the earring on the ear turned away is hidden past the limit.
    const forward = rotate(head.quaternion, [0, 0, 1]);
    const yawDeg = (Math.atan2(forward[0], forward[2]) * 180) / Math.PI;
    const hideBeyond = live.earring_hide_yaw_deg ?? 90;
    return anchors.map((anchor, index) => {
      const side = Math.sign(live.anchor_points_mm[anchor][0]);
      if (anchor.startsWith('EARLOBE') && side * yawDeg > hideBeyond) return null;
      // The second earring is the mirror image of the first: its sideways offset flips.
      const [x, y, z] = calibration.offset_m ?? [0, 0, 0];
      const own = index === 1 ? { ...calibration, offset_m: [-x, y, z] } : calibration;
      return calibrated(head.toCamera(live.anchor_points_mm[anchor]), head.quaternion, own);
    });
  };
}

/**
 * Head occluder pose (HEAD_V1). The occluder is built in canonical-face centimetres (the face mesh itself plus the
 * back of the head), so it takes the facial matrix as is: translation cm → m, the matrix's own scale × 0.01.
 * @param {number[]} matrix
 */
export function headOccluder(matrix) {
  const head = headPose(matrix);
  const scaleCm = Math.hypot(matrix[0], matrix[1], matrix[2]);
  return { position: [matrix[12], matrix[13], matrix[14]].map((v) => v * 0.01), quaternion: head.quaternion, scale: scaleCm * 0.01 };
}

// --- hand

/**
 * Camera-space positions of the 21 hand landmarks.
 * @param {{landmarks: {x: number, y: number}[], world: {x: number, y: number, z: number}[]}} hand
 * @param {number} aspect video width / height
 * @param {number} fovDeg vertical field of view
 */
export function handPoints({ landmarks, world }, aspect, fovDeg) {
  // MediaPipe world landmarks: x right, y down, z away from the camera → flip y and z for camera space.
  const metric = world.map((p) => [p.x, -p.y, -p.z]);
  const tan = Math.tan((fovDeg * Math.PI) / 360);
  const focal = 1 / (2 * tan); // in "picture heights"
  // Depth from the longest palm segment (least foreshortened): real length / length in the picture.
  const segments = [[0, 5], [0, 17], [5, 17], [0, 9]];
  let depth = 0;
  for (const [a, b] of segments) {
    const real = Math.hypot(...sub(metric[a], metric[b]));
    const picture = Math.hypot((landmarks[a].x - landmarks[b].x) * aspect, landmarks[a].y - landmarks[b].y);
    if (picture > 1e-4) depth = Math.max(depth, (focal * real) / picture);
  }
  const wrist = [
    (landmarks[0].x - 0.5) * 2 * depth * tan * aspect,
    (0.5 - landmarks[0].y) * 2 * depth * tan,
    -depth,
  ];
  return metric.map((p) => add(wrist, sub(p, metric[0])));
}

/** @param {number[][]} points @param {string} handedness */
function handFrame(points, handedness) {
  const across = normalize(sub(points[5], points[17]));
  const along = normalize(sub(points[9], points[0]));
  let normal = normalize(cross(across, along));
  if (handedness === 'Left') normal = scale(normal, -1);
  return { x: normalize(cross(along, normal)), y: along, z: normal }; // right-handed: x = y × z
}

/** @param {'WRIST_CENTER'|'FINGER'} anchor */
function handPlugin(anchor) {
  /**
   * @param {{landmarks: any[], world: any[], handedness: string, aspect: number}} input
   * @param {Calibration} calibration
   * @param {LiveSettings & {wrist_size_mm?: number[]}} live
   * @returns {Pose[]|null}
   */
  return (input, calibration, live) => {
    if (!input.landmarks) return null;
    const points = handPoints(input, input.aspect, live.camera_fov_deg);
    const frame = handFrame(points, input.handedness);
    const offsetMm = live.anchor_points_mm[anchor] ?? [0, 0, 0];
    let origin;
    let quaternion;
    if (anchor === 'FINGER') {
      // Ring finger, between the knuckle (13) and the next joint (14); the ring's hole runs along the finger.
      origin = lerp(points[13], points[14], 0.4);
      const along = normalize(sub(points[14], points[13]));
      const side = normalize(cross(along, frame.z));
      quaternion = quatFromBasis(side, frame.z, along);
    } else {
      // Watch / bracelet: the 12 o'clock side points to the fingers, the face to the back of the hand.
      origin = points[0];
      quaternion = quatFromBasis(frame.x, frame.y, frame.z);
    }
    const shifted = add(origin, rotate(quaternion, scale(offsetMm, 0.001)));
    return [calibrated(shifted, quaternion, calibration)];
  };
}

/** Hand occluder (HAND_V1): an elliptic cylinder along the forearm (wrist) or the finger (ring). */
export function handOccluder(input, anchor, live) {
  const points = handPoints(input, input.aspect, live.camera_fov_deg);
  const frame = handFrame(points, input.handedness);
  if (anchor === 'FINGER') {
    const along = normalize(sub(points[14], points[13]));
    return { position: lerp(points[13], points[14], 0.4), quaternion: quatFromBasis(normalize(cross(along, frame.z)), frame.z, along), scale: 1 };
  }
  return { position: points[0], quaternion: quatFromBasis(frame.x, frame.y, frame.z), scale: 1 };
}

/** Body anchor for clothing assets. Garment deformation/occlusion is handled by garment_engine.js. */
function bodyPlugin() {
  return ({ landmarks }, calibration = {}) => {
    if (!landmarks?.[11] || !landmarks?.[12] || !landmarks?.[23] || !landmarks?.[24]) return null;
    const shoulderWidth = Math.hypot(landmarks[11].x - landmarks[12].x, landmarks[11].y - landmarks[12].y);
    const centre = {
      x: (landmarks[11].x + landmarks[12].x + landmarks[23].x + landmarks[24].x) / 4,
      y: (landmarks[11].y + landmarks[12].y + landmarks[23].y + landmarks[24].y) / 4,
    };
    return [{ position: [(0.5 - centre.x) * 2, (0.5 - centre.y) * 2, -1], quaternion: [0, 0, 0, 1],
      scale: shoulderWidth * (calibration.scale_factor ?? 1) }];
  };
}

// --- registry

/**
 * @typedef {Object} TryOnCategoryPlugin
 * @property {'face'|'hand'} tracker
 * @property {'front'|'top'|'centre'} pivot   which point of the model's bounding box sits on the anchor
 * @property {(input: any, cal: Calibration, live: LiveSettings) => (Pose|null)[]|null} computeTransform  null = hide
 */

/** @type {Object<string, TryOnCategoryPlugin>} keyed by calibration anchor */
export const PLUGINS = {
  NOSE_BRIDGE: { tracker: 'face', pivot: 'front', computeTransform: facePlugin(['NOSE_BRIDGE']) },
  EARLOBE_LEFT: { tracker: 'face', pivot: 'top', computeTransform: facePlugin(['EARLOBE_LEFT', 'EARLOBE_RIGHT']) },
  EARLOBE_RIGHT: { tracker: 'face', pivot: 'top', computeTransform: facePlugin(['EARLOBE_RIGHT', 'EARLOBE_LEFT']) },
  NECK_BASE: { tracker: 'face', pivot: 'top', computeTransform: facePlugin(['NECK_BASE']) },
  WRIST_CENTER: { tracker: 'hand', pivot: 'centre', computeTransform: handPlugin('WRIST_CENTER') },
  FINGER: { tracker: 'hand', pivot: 'centre', computeTransform: handPlugin('FINGER') },
  BODY_CENTER: { tracker: 'pose', pivot: 'centre', computeTransform: bodyPlugin() },
};
