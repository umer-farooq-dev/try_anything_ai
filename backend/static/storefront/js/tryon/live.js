// Live mirror (P7-T01/T05/T06/T09/T10, docs/07 F2): camera → vision worker → plugin → smoothing → three.js.
// Network traffic is the try-on config, the GLB, the tracker model, session start/rendered/end and analytics
// events — never a camera frame, a snapshot or a landmark (ADR-012, P7-T12).

import { api, ApiError } from '../api.js';
import { track } from '../analytics.js';
import { ensureConsent } from '../consent.js';
import { t } from '../i18n.js';
import { showSignupWall } from '../signup_wall.js';
import { PLUGINS, handOccluder, headOccluder } from './plugins.js';
import { PoseFilter } from './smoothing.js';

const page = JSON.parse(document.getElementById('tryon-page')?.textContent || '{}');
const $ = (selector) => document.querySelector(selector);
const stage = $('[data-tryon-stage]');
const video = /** @type {HTMLVideoElement} */ ($('[data-tryon-video]'));
const canvas = /** @type {HTMLCanvasElement} */ ($('[data-tryon-canvas]'));
const guide = $('[data-tryon-guide]');
const status = $('[data-tryon-status]');
const RESOLUTIONS = [1280, 960, 640]; // docs/08 §5: camera ladder

// --- P7-T01 capability tiers

/** @returns {{supported: boolean, tier: 'LOW'|'MID'|'HIGH', reason?: string}} */
export function capability() {
  const gl = document.createElement('canvas').getContext('webgl2');
  if (!gl) return { supported: false, tier: 'LOW', reason: 'NO_WEBGL' };
  if (!navigator.mediaDevices?.getUserMedia || !window.Worker || !window.createImageBitmap) {
    return { supported: false, tier: 'LOW', reason: 'UNSUPPORTED_DEVICE' };
  }
  const memory = navigator.deviceMemory ?? 4;
  const cores = navigator.hardwareConcurrency ?? 4;
  const tier = memory >= 6 && cores >= 6 ? 'HIGH' : memory >= 3 && cores >= 4 ? 'MID' : 'LOW';
  return { supported: true, tier };
}

function deviceClass() {
  if (matchMedia('(max-width: 767px)').matches) return 'MOBILE';
  return matchMedia('(max-width: 1023px)').matches ? 'TABLET' : 'DESKTOP';
}

function say(key, params) {
  if (status) status.textContent = key ? t(key, params) : '';
}

/** Ends the session with keepalive so it also works while the page is closing. */
function endSession(id, body) {
  const cookie = document.cookie.split('; ').find((c) => c.startsWith('csrftoken='));
  return fetch(`/api/v1/tryon/sessions/${id}/end`, {
    method: 'POST',
    keepalive: true,
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': cookie ? decodeURIComponent(cookie.slice(10)) : '' },
    body: JSON.stringify(body),
  }).catch(() => {});
}

function showFallback(config) {
  $('[data-tryon-start]')?.classList.add('d-none');
  stage?.classList.add('d-none');
  const box = $('[data-tryon-fallback]');
  box?.classList.remove('d-none');
  const viewer = box?.querySelector('model-viewer');
  if (viewer && config?.glb_urls?.high) {
    viewer.setAttribute('src', config.glb_urls.high);
    viewer.classList.remove('d-none');
    import(page.static.viewer);
  }
}

// --- P7-T06 guidance (rules → translation keys)

/**
 * @param {any} result
 * @param {string} tracker
 * @param {{min_confidence: number, guidance: {min_face_share: number, max_face_share: number, centre_tolerance: number, min_light: number}}} live
 */
export function guidance(result, tracker, live) {
  const rules = live.guidance;
  if (!result) return 'guide.starting';
  if (result.light < rules.min_light) return 'guide.more_light';
  if (!result.found || result.confidence < live.min_confidence) return tracker === 'face' ? 'guide.face_not_found' : 'guide.show_wrist';
  const [x0, y0, x1, y1] = result.box;
  const width = x1 - x0;
  const centre = [(x0 + x1) / 2, (y0 + y1) / 2];
  if (tracker === 'face') {
    if (width < rules.min_face_share) return 'guide.come_closer';
    if (width > rules.max_face_share) return 'guide.step_back';
    if (Math.abs(centre[0] - 0.5) > rules.centre_tolerance || Math.abs(centre[1] - 0.5) > rules.centre_tolerance) {
      return 'guide.center_face';
    }
  }
  return '';
}

// --- the session

class LiveMirror {
  constructor(config) {
    this.config = config;
    this.live = config.live;
    this.plugin = PLUGINS[config.calibration.anchor];
    this.filters = [];
    this.facing = this.plugin.tracker === 'face' ? 'user' : 'environment';
    this.rung = 0;
    this.lod = config.lod;
    this.stableFrames = 0;
    this.lowSince = 0;
    this.frames = [];
    this.fpsSamples = [];
    this.busy = false;
    this.lastResult = null;
    this.startedAt = performance.now();
  }

  async start() {
    const device = capability();
    track('TRYON_CTA_CLICK', { product: page.product, brand: page.brand, properties: { mode: this.config.mode } });
    if (!(await ensureConsent('CAMERA_LIVE'))) {
      say('tryon.live.consent_needed');
      return;
    }
    try {
      const session = await api('/tryon/sessions', {
        method: 'POST',
        idempotencyKey: crypto.randomUUID(),
        body: { product: page.product, variant: page.variant || '', device_class: deviceClass(), tier: device.tier },
      });
      this.session = session.id;
    } catch (error) {
      if (error instanceof ApiError && error.code === 'GUEST_LIMIT_SIGNUP_REQUIRED') showSignupWall('limit');
      else if (error instanceof ApiError && ['QUOTA_EXCEEDED', 'ENTITLEMENT_DENIED'].includes(error.code)) {
        say('tryon.live.limit_reached');
        $('[data-tryon-upgrade]')?.classList.remove('d-none');
      } else say('tryon.live.error');
      return;
    }
    $('[data-tryon-start]')?.classList.add('d-none');
    stage?.classList.remove('d-none');
    say('guide.starting');
    try {
      await this.openCamera();
      track('TRYON_PERMISSION_GRANTED', { product: page.product, properties: { mode: this.config.mode } });
    } catch {
      track('TRYON_PERMISSION_DENIED', { product: page.product, properties: { mode: this.config.mode } });
      await this.fail('PERMISSION_DENIED', 'tryon.live.permission_denied');
      return;
    }
    try {
      await Promise.all([this.startWorker(), this.startScene()]);
    } catch {
      await this.fail('MODEL_LOAD_FAILED', 'tryon.live.load_failed');
      showFallback(this.config);
      return;
    }
    addEventListener('pagehide', () => this.stop('ABANDONED'));
    this.pump();
    this.loop();
    this.quality = setInterval(() => this.report(), 10_000);
  }

  async openCamera() {
    this.stream?.getTracks().forEach((track) => track.stop());
    const width = RESOLUTIONS[Math.min(this.rung, RESOLUTIONS.length - 1)];
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: { facingMode: this.facing, width: { ideal: width }, height: { ideal: Math.round((width * 3) / 4) } },
    });
    video.srcObject = this.stream;
    await video.play();
    stage.classList.toggle('is-mirrored', this.facing === 'user');
    this.scene?.resize(video.videoWidth, video.videoHeight);
  }

  startWorker() {
    this.worker = new Worker(page.static.worker, { type: 'module' });
    const modelUrl = this.config.tracker_model_url;
    return new Promise((resolve, reject) => {
      this.worker.onmessage = ({ data }) => {
        if (data.type === 'ready') resolve(data.delegate);
        else if (data.type === 'error') reject(new Error(data.reason));
        else if (data.type === 'result') this.onResult(data);
      };
      this.worker.postMessage({
        type: 'init',
        tracker: this.plugin.tracker,
        bundleUrl: new URL(page.static.bundle, location.href).href,
        wasmBase: new URL(page.static.wasm, location.href).href,
        modelUrl,
        minConfidence: this.live.min_confidence,
      });
    });
  }

  async startScene() {
    const { TryOnScene } = await import('./scene.js');
    this.scene = new TryOnScene(canvas, { fovDeg: this.live.camera_fov_deg });
    this.scene.resize(video.videoWidth || 1280, video.videoHeight || 960);
    const count = this.config.calibration.anchor.startsWith('EARLOBE') ? 2 : 1; // earrings come in pairs
    this.count = count;
    if (this.config.mode === 'LIVE_2D') {
      await this.scene.setSprite(this.config.sprite_url, this.config.size_mm, count, this.plugin.pivot);
    } else await this.scene.setModel(this.config.glb_urls[this.lod] || this.config.glb_url, count, this.plugin.pivot, this.live.lens);
    this.scene.setOccluder(this.config.calibration.occluder || 'NONE', this.live, this.config.calibration.anchor);
    this.filters = Array.from({ length: count }, () => new PoseFilter({
      minCutoff: this.live.smoothing.min_cutoff, beta: this.live.smoothing.beta,
    }));
    this.occluderFilter = new PoseFilter({ minCutoff: this.live.smoothing.min_cutoff, beta: this.live.smoothing.beta });
    if (page.variant) this.colour(page.variant);
  }

  /** P7-T01 frame pump: one frame in flight at a time; frames stay on this device. */
  pump() {
    const next = () => {
      if (this.stopped) return;
      if ('requestVideoFrameCallback' in video) video.requestVideoFrameCallback(() => this.sendFrame().finally(next));
      else requestAnimationFrame(() => this.sendFrame().finally(next));
    };
    next();
  }

  async sendFrame() {
    if (this.busy || video.readyState < 2) return;
    this.busy = true;
    const bitmap = await createImageBitmap(video);
    this.worker.postMessage({ type: 'frame', bitmap, time: performance.now() }, [bitmap]);
  }

  onResult(result) {
    this.busy = false;
    this.lastResult = result;
    const now = performance.now();
    this.frames.push(now);
    while (this.frames.length && now - this.frames[0] > 1000) this.frames.shift();
    const ok = result.found && result.confidence >= this.live.min_confidence;
    const input = this.plugin.tracker === 'face' ? result : { ...result, aspect: video.videoWidth / video.videoHeight };
    const poses = ok ? this.plugin.computeTransform(input, this.config.calibration, this.live) : null;
    if (!poses) {
      // P7-T05: hide on low confidence, and start fresh when tracking comes back.
      this.filters.forEach((filter) => filter.reset());
      this.occluderFilter?.reset();
      this.stableFrames = 0;
      this.poses = null;
    } else {
      this.poses = poses.map((pose, index) => {
        if (pose) return this.filters[index].filter(pose, now);
        this.filters[index].reset(); // hidden (e.g. the earring on the ear turned away) — start fresh when back
        return null;
      });
      const occluder = this.plugin.tracker === 'face'
        ? headOccluder(result.matrix)
        : handOccluder(input, this.config.calibration.anchor, this.live);
      this.occluderPose = this.occluderFilter.filter(occluder, now);
      this.stableFrames += 1;
      if (this.stableFrames === this.live.stable_frames && !this.rendered) this.markRendered();
    }
    const hint = guidance(result, this.plugin.tracker, this.live);
    if (guide) guide.textContent = hint ? t(hint) : '';
    this.adapt(now);
  }

  loop() {
    if (this.stopped) return;
    this.scene.update(this.poses, this.occluderPose);
    this.scene.render();
    requestAnimationFrame(() => this.loop());
  }

  async markRendered() {
    this.rendered = true;
    const startupMs = Math.round(performance.now() - this.startedAt);
    say('');
    track('TRYON_RENDERED', { product: page.product, brand: page.brand, properties: { mode: this.config.mode, startup_ms: startupMs } });
    try {
      await api(`/tryon/sessions/${this.session}/rendered`, { method: 'POST', body: { startup_ms: startupMs } });
    } catch {
      /* the server's stale-session task settles it */
    }
  }

  /** P7-T10 quality ladder: lower camera resolution → lighter model → "not fully supported" hint. */
  adapt(now) {
    const fps = this.frames.length;
    if (fps >= this.live.fps_floor || !this.rendered) {
      this.lowSince = 0;
      return;
    }
    this.lowSince ||= now;
    if (now - this.lowSince < this.live.low_fps_seconds * 1000) return;
    this.lowSince = 0;
    if (this.rung < RESOLUTIONS.length - 1) {
      this.rung += 1;
      this.openCamera().catch(() => {});
    } else if (this.config.mode === 'LIVE_3D' && this.lod !== 'low' && this.config.glb_urls?.low) {
      this.lod = 'low';
      this.scene.setModel(this.config.glb_urls.low, this.count, this.plugin.pivot, this.live.lens).then(() => this.colour(this.variant));
    } else {
      $('[data-tryon-slow]')?.classList.remove('d-none');
    }
  }

  report() {
    const fps = this.frames.length;
    this.fpsSamples.push(fps);
    track('TRYON_QUALITY', {
      product: page.product,
      properties: { mode: this.config.mode, fps, confidence: Number((this.lastResult?.confidence ?? 0).toFixed(2)) },
    });
  }

  /** ADR-018 colour switch: material overrides on the cached model, no download. */
  colour(variant) {
    this.variant = variant;
    const row = this.config.materials.find((item) => item.variant === variant);
    this.scene?.applyMaterials(row?.overrides ?? {});
  }

  async switchCamera() {
    this.facing = this.facing === 'user' ? 'environment' : 'user';
    await this.openCamera().catch(() => {});
  }

  /** Local snapshot: drawn on this device and saved by the browser; it is never uploaded. */
  snapshot() {
    const shot = document.createElement('canvas');
    shot.width = video.videoWidth;
    shot.height = video.videoHeight;
    const context = shot.getContext('2d');
    if (this.facing === 'user') {
      context.translate(shot.width, 0);
      context.scale(-1, 1);
    }
    context.drawImage(video, 0, 0, shot.width, shot.height);
    this.scene.render();
    context.drawImage(canvas, 0, 0, shot.width, shot.height);
    const link = document.createElement('a');
    link.download = `${page.slug || 'try-on'}.png`;
    link.href = shot.toDataURL('image/png');
    link.click();
  }

  averageFps() {
    if (!this.fpsSamples.length) return this.frames.length || undefined;
    return Number((this.fpsSamples.reduce((a, b) => a + b, 0) / this.fpsSamples.length).toFixed(1));
  }

  async fail(reason, message) {
    say(message);
    this.stopped = true;
    this.stream?.getTracks().forEach((track) => track.stop());
    this.worker?.terminate();
    if (this.session) await endSession(this.session, { status: 'FAILED', failure_reason: reason });
    this.session = null;
  }

  stop(statusValue = 'COMPLETED') {
    if (this.stopped && !this.session) return;
    this.stopped = true;
    clearInterval(this.quality);
    this.stream?.getTracks().forEach((track) => track.stop());
    this.worker?.terminate();
    if (this.session) {
      const body = this.rendered
        ? { status: statusValue === 'ABANDONED' ? 'ABANDONED' : 'COMPLETED', avg_fps: this.averageFps() }
        : { status: 'ABANDONED' };
      endSession(this.session, body);
      this.session = null;
    }
  }
}

// --- page wiring

async function main() {
  if (!page.product) return;
  const device = capability();
  let config;
  try {
    const device = deviceClass() === 'DESKTOP' ? 'DESKTOP' : 'MOBILE';
    config = await api(`/products/${page.product}/tryon-config?device=${device}&tier=${capability().tier}`);
  } catch {
    showFallback(null);
    return;
  }
  if (!device.supported || !['LIVE_2D', 'LIVE_3D'].includes(config.mode) || !PLUGINS[config.calibration?.anchor]) {
    showFallback(config);
    return;
  }
  const mirror = new LiveMirror(config);
  const begin = $('[data-tryon-begin]');
  begin?.addEventListener('click', () => {
    begin.disabled = true;
    mirror.start().finally(() => {
      if (!mirror.session) begin.disabled = false;
    });
  });
  if (begin) begin.disabled = false;
  $('[data-tryon-stop]')?.addEventListener('click', () => {
    mirror.stop('COMPLETED');
    location.href = page.pdp_url;
  });
  $('[data-tryon-snapshot]')?.addEventListener('click', () => mirror.snapshot());
  $('[data-tryon-flip]')?.addEventListener('click', () => mirror.switchCamera());
  document.querySelectorAll('[data-tryon-variant]').forEach((button) => {
    button.addEventListener('click', () => {
      document.querySelectorAll('[data-tryon-variant]').forEach((other) => other.setAttribute('aria-pressed', 'false'));
      button.setAttribute('aria-pressed', 'true');
      mirror.colour(button.dataset.tryonVariant);
      track('TRYON_COLOR_SWITCH', { product: page.product, properties: { variant: button.dataset.tryonVariant } });
    });
  });
  document.querySelectorAll('[data-tryon-report]').forEach((button) => {
    button.addEventListener('click', async () => {
      try {
        await api('/tryon/alignment-reports', {
          method: 'POST',
          body: { asset_version: config.asset_version, device_class: deviceClass(), reason: button.dataset.tryonReport },
        });
        say('tryon.live.report_thanks');
      } catch {
        say('tryon.live.error');
      }
    });
  });
}

main();
