// P8 unit acceptance (phase-08.md): the dress capture guide and the 1.5 s hold before the countdown.
import { describe, expect, it } from 'vitest';

import { Hold, bodyGuide, captureSize } from '../../backend/static/storefront/js/tryon/bodyGuide.js';

const RULES = { min_height: 0.6, max_height: 0.9, level: 0.05, arms: 0.08, visibility: 0.6 };

/** A standing person: nose at `top`, ankles at `bottom`, wrists `armGap` away from the hips. */
function person({ top = 0.1, bottom = 0.85, armGap = 0.12, shoulderTilt = 0, visibility = 0.9 } = {}) {
  const points = Array.from({ length: 33 }, () => ({ x: 0.5, y: 0.5, visibility }));
  const at = (index, x, y) => (points[index] = { x, y, visibility });
  at(0, 0.5, top);
  at(11, 0.42, top + 0.12);
  at(12, 0.58, top + 0.12 + shoulderTilt);
  at(23, 0.45, (top + bottom) / 2);
  at(24, 0.55, (top + bottom) / 2);
  at(15, 0.45 - armGap, (top + bottom) / 2);
  at(16, 0.55 + armGap, (top + bottom) / 2);
  at(27, 0.46, bottom);
  at(28, 0.54, bottom);
  return { found: true, people: 1, landmarks: points };
}

describe('bodyGuide', () => {
  it('asks to step back when the body is taller than 90% of the frame', () => {
    expect(bodyGuide(person({ top: 0.02, bottom: 0.97 }), RULES)).toBe('guide.step_back');
  });

  it('asks to come closer, for the whole body, level shoulders, arms apart, one person', () => {
    expect(bodyGuide(person({ top: 0.3, bottom: 0.7 }), RULES)).toBe('guide.come_closer');
    expect(bodyGuide(person({ visibility: 0.3 }), RULES)).toBe('guide.full_body');
    expect(bodyGuide(null, RULES)).toBe('guide.full_body');
    expect(bodyGuide(person({ shoulderTilt: 0.08 }), RULES)).toBe('guide.stand_straight');
    expect(bodyGuide(person({ armGap: 0.02 }), RULES)).toBe('guide.arms_apart');
    expect(bodyGuide({ ...person(), people: 2 }, RULES)).toBe('guide.one_person');
  });

  it('passes a good pose', () => {
    expect(bodyGuide(person(), RULES)).toBe('');
  });
});

describe('Hold', () => {
  it('starts the countdown only after 1.5 s of all rules passing, and restarts on a break', () => {
    const hold = new Hold(1.5);
    expect(hold.update(true, 0)).toBe(false);
    expect(hold.update(true, 1400)).toBe(false);
    expect(hold.update(false, 1450)).toBe(false); // a break resets the clock
    expect(hold.update(true, 1500)).toBe(false);
    expect(hold.update(true, 2900)).toBe(false);
    expect(hold.update(true, 3000)).toBe(true);
  });
});

describe('captureSize', () => {
  it('limits the long side to 1920 px and never upscales', () => {
    expect(captureSize(3840, 2160, 1920)).toEqual([1920, 1080]);
    expect(captureSize(1280, 720, 1920)).toEqual([1280, 720]);
  });
});
