// One-Euro filter (Casiez et al. 2012), docs/08 §5: steady when the head is still, quick when it moves.
// minCutoff and beta come from the console (3D assets → Live try-on settings).

/** @param {number} cutoff @param {number} dt */
function alpha(cutoff, dt) {
  const tau = 1 / (2 * Math.PI * cutoff);
  return 1 / (1 + tau / dt);
}

export class OneEuro {
  /** @param {{minCutoff: number, beta: number, dCutoff?: number}} options */
  constructor({ minCutoff, beta, dCutoff = 1 }) {
    this.minCutoff = minCutoff;
    this.beta = beta;
    this.dCutoff = dCutoff;
    this.reset();
  }

  reset() {
    /** @type {number|null} */
    this.x = null;
    this.dx = 0;
    this.t = 0;
  }

  /**
   * @param {number} value
   * @param {number} timeMs
   * @returns {number}
   */
  filter(value, timeMs) {
    if (this.x === null) {
      this.x = value;
      this.t = timeMs;
      return value;
    }
    const dt = Math.max((timeMs - this.t) / 1000, 1e-3);
    this.t = timeMs;
    const dx = (value - this.x) / dt;
    this.dx += alpha(this.dCutoff, dt) * (dx - this.dx);
    const cutoff = this.minCutoff + this.beta * Math.abs(this.dx);
    this.x += alpha(cutoff, dt) * (value - this.x);
    return this.x;
  }
}

/** Filters a pose: position (3), quaternion (4, sign-continuous, renormalised) and scale. */
export class PoseFilter {
  /** @param {{minCutoff: number, beta: number}} options */
  constructor(options) {
    this.filters = Array.from({ length: 8 }, () => new OneEuro(options));
    /** @type {number[]|null} */
    this.lastQuat = null;
  }

  reset() {
    this.filters.forEach((f) => f.reset());
    this.lastQuat = null;
  }

  /**
   * @param {{position: number[], quaternion: number[], scale: number}} pose
   * @param {number} timeMs
   */
  filter(pose, timeMs) {
    let q = pose.quaternion;
    // q and -q are the same rotation: keep the sign closest to the last one so the filter never averages through 0.
    if (this.lastQuat && q.reduce((sum, v, i) => sum + v * this.lastQuat[i], 0) < 0) q = q.map((v) => -v);
    const position = pose.position.map((v, i) => this.filters[i].filter(v, timeMs));
    const raw = q.map((v, i) => this.filters[3 + i].filter(v, timeMs));
    const length = Math.hypot(...raw) || 1;
    const quaternion = raw.map((v) => v / length);
    this.lastQuat = quaternion;
    return { position, quaternion, scale: this.filters[7].filter(pose.scale, timeMs) };
  }
}
