// Dress photo capture guide (docs/08 §5.2, P8-T09): pose landmarks → one message key, and a hold timer that starts
// the countdown only after every rule has passed continuously. Thresholds come from the console (photo settings).

const NOSE = 0;
const SHOULDERS = [11, 12];
const WRISTS = [15, 16];
const HIPS = [23, 24];
const ANKLES = [27, 28];
const REQUIRED = [NOSE, ...SHOULDERS, ...HIPS, ...ANKLES];
const UPPER = [NOSE, ...SHOULDERS, ...HIPS]; // tops: head to hips is enough

/**
 * @typedef {{x: number, y: number, visibility: number}} Point
 * @typedef {{min_height: number, max_height: number, level: number, arms: number, visibility: number,
 *   framing?: string, upper_min_height?: number, upper_max_height?: number}} Rules
 */

/**
 * The first rule that fails, as a translation key; '' when the pose is ready for the photo.
 * @param {{found: boolean, people?: number, landmarks?: Point[]} | null} result
 * @param {Rules} rules
 * @returns {string}
 */
export function bodyGuide(result, rules) {
  const upper = rules.framing === 'UPPER';
  const required = upper ? UPPER : REQUIRED;
  const missing = upper ? 'guide.upper_body' : 'guide.full_body';
  if (!result?.found || !result.landmarks) return missing;
  if ((result.people ?? 1) > 1) return 'guide.one_person';
  const points = result.landmarks;
  if (required.some((index) => (points[index]?.visibility ?? 0) < rules.visibility)) return missing;
  const ys = required.map((index) => points[index].y);
  const height = Math.max(...ys) - Math.min(...ys);
  if (height > (upper ? rules.upper_max_height ?? 0.85 : rules.max_height)) return 'guide.step_back';
  if (height < (upper ? rules.upper_min_height ?? 0.4 : rules.min_height)) return 'guide.come_closer';
  if (Math.abs(points[SHOULDERS[0]].y - points[SHOULDERS[1]].y) > rules.level) return 'guide.stand_straight';
  if (upper) return ''; // tops: arms by the sides are fine, and the hands are often below a laptop camera's frame
  const armsApart = WRISTS.every((wrist, side) => {
    const hand = points[wrist];
    return hand && hand.visibility >= rules.visibility && Math.abs(hand.x - points[HIPS[side]].x) >= rules.arms;
  });
  if (!armsApart) return 'guide.arms_apart';
  return '';
}

/** Ready only after the rules have held for `seconds` without a break (docs/08 §5.2: 1.5 s). */
export class Hold {
  /** @param {number} seconds */
  constructor(seconds) {
    this.ms = seconds * 1000;
    this.since = null;
  }

  /**
   * @param {boolean} passing
   * @param {number} now  milliseconds
   * @returns {boolean} true once the pose has held long enough
   */
  update(passing, now) {
    if (!passing) {
      this.since = null;
      return false;
    }
    this.since ??= now;
    return now - this.since >= this.ms;
  }
}

/**
 * Photo size for upload: the long side at most `maxPx` (docs/08 §5.2: ≤ 1920 px), never upscaled.
 * @param {number} width
 * @param {number} height
 * @param {number} maxPx
 */
export function captureSize(width, height, maxPx) {
  const scale = Math.min(1, maxPx / Math.max(width, height));
  return [Math.round(width * scale), Math.round(height * scale)];
}
