import { describe, expect, it } from 'vitest';
import { cameraJoints, garmentPose, JOINTS, quatBetween } from '../../backend/static/storefront/js/tryon/garment3d/retarget.js';

const FOV = 63;
const ASPECT = 4 / 3;
const TAN = Math.tan((FOV * Math.PI) / 360);

/**
 * A synthetic person: metric joints (x right, y down, z towards the camera smaller) around the hip centre, turned by
 * `yawDeg` about the vertical axis, standing `depth` metres in front of the camera with the hip centre at screen (u, v).
 */
function person({ depth = 2.2, yawDeg = 0, u = 0.5, v = 0.6, leftArm = [0.15, 0.3, 0], visibility = 0.95 } = {}) {
  const body = {
    nose: [0, -0.62, -0.1], leftShoulder: [0.2, -0.5, 0], rightShoulder: [-0.2, -0.5, 0],
    leftElbow: [0.2 + leftArm[0], -0.5 + leftArm[1], leftArm[2]], rightElbow: [-0.35, -0.2, 0],
    leftWrist: [0.2 + leftArm[0] * 2, -0.5 + leftArm[1] * 2, leftArm[2] * 2], rightWrist: [-0.5, 0.1, 0],
    leftHip: [0.1, 0, 0], rightHip: [-0.1, 0, 0],
  };
  const a = (yawDeg * Math.PI) / 180;
  // Turning to the wearer's left (positive yaw) brings the right shoulder nearer the camera (smaller z).
  const rot = ([x, y, z]) => [x * Math.cos(a) - z * Math.sin(a), y, x * Math.sin(a) + z * Math.cos(a)];
  const world = Array.from({ length: 33 }, () => ({ x: 0, y: 0, z: 0 }));
  const points = Array.from({ length: 33 }, () => ({ x: 0.5, y: 0.5, visibility: 0 }));
  const hip = [(u * 2 - 1) * depth * TAN * ASPECT, (1 - v * 2) * depth * TAN, -depth];
  for (const [name, p] of Object.entries(body)) {
    const [x, y, z] = rot(p);
    world[JOINTS[name]] = { x, y, z };
    const cam = [hip[0] + x, hip[1] - y, hip[2] - z];
    points[JOINTS[name]] = {
      x: (cam[0] / (-cam[2] * TAN * ASPECT) + 1) / 2,
      y: (1 - cam[1] / (-cam[2] * TAN)) / 2,
      visibility,
    };
  }
  return { points, world };
}

describe('garment3d retarget (P14-T04)', () => {
  it('recovers the distance to the camera from metric versus on-screen lengths', () => {
    for (const depth of [1.2, 2.0, 3.0]) {
      const { points, world } = person({ depth });
      expect(cameraJoints(points, world, FOV, ASPECT).depth).toBeCloseTo(depth, 1);
    }
  });

  it('puts the joints where the camera picture shows them (moving closer and farther)', () => {
    const { points, world } = person({ depth: 1.5, u: 0.4 });
    const { joints } = cameraJoints(points, world, FOV, ASPECT);
    const s = joints.leftShoulder;
    const screenX = (s[0] / (-s[2] * TAN * ASPECT) + 1) / 2;
    expect(screenX).toBeCloseTo(points[JOINTS.leftShoulder].x, 2);
  });

  it('faces the camera when standing straight, and turns with the body', () => {
    const front = garmentPose(...Object.values(person()), { fovDeg: FOV, aspect: ASPECT });
    expect(front.facingCamera).toBe(true);
    expect(front.frame.forward[2]).toBeGreaterThan(0.99);
    const turned = garmentPose(...Object.values(person({ yawDeg: 40 })), { fovDeg: FOV, aspect: ASPECT });
    expect(turned.frame.forward[2]).toBeCloseTo(Math.cos((40 * Math.PI) / 180), 1);
    expect(Math.abs(turned.frame.forward[0])).toBeGreaterThan(0.5);
  });

  it('gives arm directions in the garment frame (raised arm points up)', () => {
    const up = garmentPose(...Object.values(person({ leftArm: [0.05, -0.3, 0] })), { fovDeg: FOV, aspect: ASPECT });
    expect(up.left.upper[1]).toBeGreaterThan(0.9); // +y = up in the garment frame
    const down = garmentPose(...Object.values(person({ leftArm: [0.05, 0.3, 0] })), { fovDeg: FOV, aspect: ASPECT });
    expect(down.left.upper[1]).toBeLessThan(-0.9);
  });

  it('refuses to place the garment when the torso is not reliably tracked', () => {
    const { points, world } = person({ visibility: 0.3 });
    expect(garmentPose(points, world, { fovDeg: FOV, aspect: ASPECT })).toBeNull();
  });

  it('quatBetween turns one direction into another', () => {
    const q = quatBetween([1, 0, 0], [0, 1, 0]);
    expect(q[2]).toBeCloseTo(Math.SQRT1_2, 5);
    expect(q[3]).toBeCloseTo(Math.SQRT1_2, 5);
  });
});
