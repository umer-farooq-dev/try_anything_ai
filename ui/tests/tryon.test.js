// @vitest-environment jsdom
// P7 unit acceptance (phase-07.md): glasses transform within 2 mm, One-Euro jitter −60 % with < 100 ms lag,
// hand plugins, guidance rules.
import { describe, expect, it } from 'vitest';

import { OneEuro, PoseFilter } from '../../backend/static/storefront/js/tryon/smoothing.js';
import { PLUGINS, handPoints, quatFromEuler, rotate } from '../../backend/static/storefront/js/tryon/plugins.js';

const LIVE = {
  anchor_points_mm: {
    NOSE_BRIDGE: [0, 32.7, 52.4],
    EARLOBE_LEFT: [-78, -18, -35],
    EARLOBE_RIGHT: [78, -18, -35],
    NECK_BASE: [0, -150, -10],
    WRIST_CENTER: [0, 0, 0],
  },
  camera_fov_deg: 63,
};

/** Column-major matrix: rotation about Y by `yawDeg`, translation in cm. */
function faceMatrix(yawDeg, [tx, ty, tz]) {
  const a = (yawDeg * Math.PI) / 180;
  const [c, s] = [Math.cos(a), Math.sin(a)];
  return [c, 0, -s, 0, 0, 1, 0, 0, s, 0, c, 0, tx, ty, tz, 1];
}

const close = (a, b, metres) => a.every((v, i) => Math.abs(v - b[i]) <= metres);

it('BODY_CENTER provides a pose anchor for automatic clothing assets', () => {
  const points = Array.from({ length: 33 }, () => ({ x: 0.5, y: 0.5, visibility: 0.9 }));
  points[11] = { x: 0.65, y: 0.3, visibility: 0.9 }; points[12] = { x: 0.35, y: 0.3, visibility: 0.9 };
  points[23] = { x: 0.6, y: 0.65, visibility: 0.9 }; points[24] = { x: 0.4, y: 0.65, visibility: 0.9 };
  expect(PLUGINS.BODY_CENTER.computeTransform({ landmarks: points }, { scale_factor: 1 }, LIVE)).toHaveLength(1);
});

describe('glasses plugin', () => {
  it('P7 places the bridge anchor within 2 mm of the expected point (frontal and turned head)', () => {
    const calibration = { anchor: 'NOSE_BRIDGE', offset_m: [0, 0, 0], rotation_deg: [0, 0, 0], scale_factor: 1 };
    const frontal = PLUGINS.NOSE_BRIDGE.computeTransform({ matrix: faceMatrix(0, [2, -1, -50]) }, calibration, LIVE);
    // bridge (0, 3.27, 5.24) cm + translation (2, -1, -50) cm → metres
    expect(close(frontal[0].position, [0.02, 0.0227, -0.4476], 0.002)).toBe(true);
    expect(frontal[0].scale).toBe(1);

    const turned = PLUGINS.NOSE_BRIDGE.computeTransform({ matrix: faceMatrix(45, [0, 0, -50]) }, calibration, LIVE);
    const expected = rotate(quatFromEuler([0, 45, 0]), [0, 0.0327, 0.0524]).map((v, i) => v + [0, 0, -0.5][i]);
    expect(close(turned[0].position, expected, 0.002)).toBe(true);
  });

  it('applies the calibration offset in the head frame', () => {
    const calibration = { anchor: 'NOSE_BRIDGE', offset_m: [0, -0.004, 0.012] };
    const [pose] = PLUGINS.NOSE_BRIDGE.computeTransform({ matrix: faceMatrix(0, [0, 0, -50]) }, calibration, LIVE);
    expect(close(pose.position, [0, 0.0287, -0.4356], 0.0005)).toBe(true);
  });

  it('hides when there is no face', () => {
    expect(PLUGINS.NOSE_BRIDGE.computeTransform({}, { anchor: 'NOSE_BRIDGE' }, LIVE)).toBeNull();
  });

  it('earrings come as a mirrored pair on both earlobes', () => {
    const poses = PLUGINS.EARLOBE_LEFT.computeTransform({ matrix: faceMatrix(0, [0, 0, -50]) },
      { anchor: 'EARLOBE_LEFT', offset_m: [0.002, 0, 0] }, LIVE);
    expect(poses).toHaveLength(2);
    expect(poses[0].position[0]).toBeCloseTo(-0.076, 3);
    expect(poses[1].position[0]).toBeCloseTo(0.076, 3);
  });
});

describe('hand plugins', () => {
  // A flat right hand facing the camera 40 cm away: palm 8 cm wide, 9 cm from wrist to the middle knuckle.
  const world = Array.from({ length: 21 }, () => ({ x: 0, y: 0, z: 0 }));
  world[0] = { x: 0, y: 0.045, z: 0 };
  world[5] = { x: -0.04, y: -0.04, z: 0 };
  world[9] = { x: 0, y: -0.045, z: 0 };
  world[13] = { x: 0.02, y: -0.04, z: 0 };
  world[14] = { x: 0.02, y: -0.07, z: 0 };
  world[17] = { x: 0.04, y: -0.035, z: 0 };
  const focal = 1 / (2 * Math.tan((63 * Math.PI) / 360));
  const landmarks = world.map((p) => ({ x: 0.5 + (p.x * focal) / 0.4 / (4 / 3), y: 0.5 + (p.y * focal) / 0.4 }));

  it('recovers the hand distance from its size in the picture', () => {
    const points = handPoints({ landmarks, world }, 4 / 3, 63);
    expect(points[0][2]).toBeCloseTo(-0.4, 2);
  });

  it('puts a watch on the wrist and a ring on the ring finger', () => {
    const input = { landmarks, world, handedness: 'Right', aspect: 4 / 3 };
    const [watch] = PLUGINS.WRIST_CENTER.computeTransform(input, { anchor: 'WRIST_CENTER' }, LIVE);
    expect(close(watch.position, [0, -0.045, -0.4], 0.01)).toBe(true);
    const [ring] = PLUGINS.FINGER.computeTransform(input, { anchor: 'FINGER' }, { ...LIVE, anchor_points_mm: { FINGER: [0, 0, 0] } });
    expect(ring.position[1]).toBeGreaterThan(0.04);
  });
});

describe('One-Euro smoothing', () => {
  it('P7 cuts jitter variance by ≥ 60 % without more than 100 ms lag', () => {
    let seed = 7;
    const noise = () => ((seed = (seed * 16807) % 2147483647) / 2147483647 - 0.5) * 0.004; // ±2 mm
    const filter = new OneEuro({ minCutoff: 1, beta: 10 });
    const raw = [];
    const smooth = [];
    for (let i = 0; i < 300; i += 1) {
      const value = 0.1 + noise();
      raw.push(value - 0.1);
      smooth.push(filter.filter(value, i * 33) - 0.1);
    }
    const variance = (list) => list.slice(30).reduce((sum, v) => sum + v * v, 0) / (list.length - 30);
    expect(variance(smooth)).toBeLessThan(variance(raw) * 0.4);

    // A real move (a 5 cm step): the filter must reach 90 % within 100 ms.
    const mover = new OneEuro({ minCutoff: 1, beta: 10 });
    for (let i = 0; i < 30; i += 1) mover.filter(0, i * 16);
    let reached = Infinity;
    for (let i = 30; i < 60; i += 1) {
      const out = mover.filter(0.05, i * 16);
      if (out >= 0.045 && reached === Infinity) reached = (i - 30) * 16;
    }
    expect(reached).toBeLessThanOrEqual(100);
  });

  it('keeps quaternions unit length and never flips through zero', () => {
    const filter = new PoseFilter({ minCutoff: 1, beta: 10 });
    const a = filter.filter({ position: [0, 0, 0], quaternion: [0, 0, 0, 1], scale: 1 }, 0);
    const b = filter.filter({ position: [0, 0, 0], quaternion: [0, 0, 0, -1], scale: 1 }, 33);
    expect(Math.hypot(...b.quaternion)).toBeCloseTo(1, 6);
    expect(b.quaternion[3]).toBeCloseTo(a.quaternion[3], 6);
  });
});

describe('guidance', () => {
  it('uses the console thresholds: a normal webcam distance is not "come closer"', async () => {
    const { guidance } = await import('../../backend/static/storefront/js/tryon/live.js');
    const live = { min_confidence: 0.5, guidance: { min_face_share: 0.12, max_face_share: 0.75, centre_tolerance: 0.3, min_light: 0.15 } };
    const face = (x0, x1, light = 0.5) => ({ found: true, confidence: 1, light, box: [x0, 0.3, x1, 0.6] });
    expect(guidance(face(0.42, 0.58), 'face', live)).toBe(''); // 16 % of the picture: fine
    expect(guidance(face(0.46, 0.54), 'face', live)).toBe('guide.come_closer');
    expect(guidance(face(0.1, 0.9), 'face', live)).toBe('guide.step_back');
    expect(guidance(face(0.42, 0.58, 0.05), 'face', live)).toBe('guide.more_light');
    expect(guidance({ found: false, confidence: 0, light: 0.5 }, 'hand', live)).toBe('guide.show_wrist');
  });
});

describe('P9 watch and earrings', () => {
  // A right hand, back of the hand to the camera, 40 cm away (world landmarks in metres, y down like MediaPipe).
  const world = Array.from({ length: 21 }, () => ({ x: 0, y: 0, z: 0 }));
  world[0] = { x: 0, y: 0.045, z: 0 };
  world[5] = { x: -0.04, y: -0.04, z: 0 };
  world[9] = { x: 0, y: -0.045, z: 0 };
  world[13] = { x: 0.02, y: -0.04, z: 0 };
  world[14] = { x: 0.02, y: -0.07, z: 0 };
  world[17] = { x: 0.04, y: -0.035, z: 0 };
  const focal = 1 / (2 * Math.tan((63 * Math.PI) / 360));
  const project = (points) => points.map((p) => ({ x: 0.5 + (p.x * focal) / 0.4 / (4 / 3), y: 0.5 + (p.y * focal) / 0.4 }));
  const live = { anchor_points_mm: { WRIST_CENTER: [0, 0, 0], FINGER: [0, 0, 0] }, camera_fov_deg: 63 };

  it('puts the watch case centre within 3 mm of the wrist on a synthetic hand', () => {
    const [watch] = PLUGINS.WRIST_CENTER.computeTransform(
      { landmarks: project(world), world, handedness: 'Right', aspect: 4 / 3 }, { anchor: 'WRIST_CENTER' }, live);
    const wrist = [0, -0.045, -0.4];
    expect(Math.hypot(...watch.position.map((v, i) => v - wrist[i]))).toBeLessThan(0.003);
  });

  it('mirrors handedness: a left hand (mirror image) still faces the watch to the back of the hand', () => {
    const face = (pose) => rotate(pose.quaternion, [0, 0, 1]);
    const right = PLUGINS.WRIST_CENTER.computeTransform(
      { landmarks: project(world), world, handedness: 'Right', aspect: 4 / 3 }, { anchor: 'WRIST_CENTER' }, live)[0];
    const mirrored = world.map((p) => ({ ...p, x: -p.x }));
    const left = PLUGINS.WRIST_CENTER.computeTransform(
      { landmarks: project(mirrored), world: mirrored, handedness: 'Left', aspect: 4 / 3 }, { anchor: 'WRIST_CENTER' }, live)[0];
    expect(face(right)[2]).toBeCloseTo(face(left)[2], 6);
  });

  it('hides the earring on the ear turned away from the camera', () => {
    const settings = { ...LIVE, earring_hide_yaw_deg: 30 };
    const pair = (yaw) => PLUGINS.EARLOBE_LEFT.computeTransform({ matrix: faceMatrix(yaw, [0, 0, -50]) },
      { anchor: 'EARLOBE_LEFT' }, settings);
    expect(pair(0).every(Boolean)).toBe(true);
    const turned = [pair(45), pair(-45)];
    turned.forEach((poses) => expect(poses.filter(Boolean)).toHaveLength(1));
    expect(turned[0].findIndex((p) => p === null)).not.toBe(turned[1].findIndex((p) => p === null));
  });
});
