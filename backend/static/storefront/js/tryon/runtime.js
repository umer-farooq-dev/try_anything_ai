/** Shared on-device runtime primitives for every TryAnything category. */
export function detectCapabilities(env = globalThis) {
  const canvas = env.document?.createElement?.('canvas');
  const webgl2 = Boolean(canvas?.getContext?.('webgl2'));
  const webgpu = Boolean(env.navigator?.gpu);
  const camera = Boolean(env.navigator?.mediaDevices?.getUserMedia);
  const worker = Boolean(env.Worker);
  const bitmap = Boolean(env.createImageBitmap);
  const memory = Number(env.navigator?.deviceMemory ?? 4);
  const cores = Number(env.navigator?.hardwareConcurrency ?? 4);
  const supported = webgl2 && camera && worker && bitmap;
  const tier = memory >= 6 && cores >= 6 ? 'HIGH' : memory >= 3 && cores >= 4 ? 'MID' : 'LOW';
  return { supported, tier, webgl2, webgpu, camera, worker, bitmap,
    reason: supported ? undefined : 'UNSUPPORTED_DEVICE' };
}

export function validateManifest(manifest) {
  const missing = ['mode', 'tracker', 'asset_version'].filter((key) => !manifest?.[key]);
  if (missing.length) throw new Error(`TRYON_MANIFEST_MISSING:${missing.join(',')}`);
  if (!['LIVE_2D', 'LIVE_3D'].includes(manifest.mode)) throw new Error('TRYON_MANIFEST_MODE');
  if (!['face', 'hand', 'pose'].includes(manifest.tracker)) throw new Error('TRYON_MANIFEST_TRACKER');
  return manifest;
}

/** One frame in flight: prevents camera backlog and keeps latency bounded. */
export class FrameScheduler {
  constructor(video, onFrame, env = globalThis) { this.video = video; this.onFrame = onFrame; this.env = env; this.running = false; this.busy = false; this.handle = null; }
  start() { if (!this.running) { this.running = true; this.#schedule(); } }
  stop() { this.running = false; if (this.handle != null && this.env.cancelAnimationFrame) this.env.cancelAnimationFrame(this.handle); this.handle = null; }
  async #tick() {
    if (!this.running) return;
    try {
      if (!this.busy && this.video.readyState >= 2) {
        this.busy = true;
        const bitmap = await this.env.createImageBitmap(this.video);
        await this.onFrame(bitmap, this.env.performance?.now?.() ?? Date.now());
      }
    } finally { this.busy = false; this.#schedule(); }
  }
  #schedule() {
    if (!this.running) return;
    if (typeof this.video.requestVideoFrameCallback === 'function') this.handle = this.video.requestVideoFrameCallback(() => this.#tick());
    else this.handle = this.env.requestAnimationFrame(() => this.#tick());
  }
}

/** Stable ordering for body/hand/hair/head masks supplied by a category plugin. */
export function composeOcclusionMasks(masks = []) {
  return masks.filter(Boolean).map((mask, index) => ({ ...mask, order: mask.order ?? index })).sort((a, b) => a.order - b.order);
}

export class FpsWindow {
  constructor(windowMs = 1000) { this.windowMs = windowMs; this.frames = []; }
  mark(now) { this.frames.push(now); while (this.frames.length && now - this.frames[0] > this.windowMs) this.frames.shift(); return this.frames.length; }
  reset() { this.frames = []; }
}
