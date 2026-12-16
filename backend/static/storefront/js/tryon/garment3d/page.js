// Live 3D garment page (ADR-038, P14-T07): consent → camera → pose in the vision worker → rigged garment drawn over
// the picture. Inference and rendering run in separate loops. Camera frames stay on this device; the preview picture
// is composed here and saved or shared only when the shopper asks.

import { ensureConsent } from '../../consent.js';
import { t } from '../../i18n.js';
import { GarmentEngine } from './engine.js';

const page = JSON.parse(document.getElementById('garment-page')?.textContent || '{}');
const $ = (selector) => document.querySelector(selector);
const video = /** @type {HTMLVideoElement} */ ($('[data-garment-video]'));
const canvas = /** @type {HTMLCanvasElement} */ ($('[data-garment-canvas]'));
const show = (selector, visible) => $(selector)?.classList.toggle('d-none', !visible);
const cal = page.calibration || {};
const state = { stream: null, worker: null, engine: null, busy: false, last: null, colour: 0, running: false, spoken: '' };

function status(key) {
  const node = $('[data-garment-status]');
  if (node) node.textContent = key ? t(key) : '';
}

/** On-screen guidance, also spoken (the shopper stands back from the screen). */
function guide(key) {
  const node = $('[data-garment-guide]');
  const text = key ? t(key) : '';
  if (node) node.textContent = text;
  if (text && text !== state.spoken && 'speechSynthesis' in window && !speechSynthesis.speaking) {
    state.spoken = text;
    const line = new SpeechSynthesisUtterance(text);
    line.lang = document.documentElement.lang || 'en';
    speechSynthesis.speak(line);
  }
  if (!text) state.spoken = '';
}

function guidanceFor(result) {
  if (!result?.found) return 'tryon.dress.show_body';
  const p = result.landmarks;
  const seen = (i) => (p[i]?.visibility ?? 0) >= (cal.min_visibility ?? 0.6);
  if (!seen(11) || !seen(12)) return 'tryon.dress.show_body';
  if (!seen(23) || !seen(24)) return 'guide.step_back';
  if (Math.abs(p[11].x - p[12].x) < 0.1) return 'guide.come_closer';
  if (!state.engine?.pose) return 'guide.face_not_found'; // turned away: no guessed back view
  return '';
}

async function start() {
  if (!(await ensureConsent('CAMERA_LIVE'))) return status('tryon.live.consent_needed');
  try {
    state.stream = await navigator.mediaDevices.getUserMedia({
      audio: false, video: { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 720 } },
    });
  } catch {
    return status('tryon.live.permission_denied');
  }
  video.srcObject = state.stream;
  await video.play();
  show('[data-garment-start]', false);
  show('[data-garment-stage]', true);
  show('[data-garment-tools]', true);
  guide('guide.starting');
  try {
    state.engine = new GarmentEngine(canvas, {
      fovDeg: cal.fov_deg, shoulderReference: cal.shoulder_reference, torsoReference: cal.torso_reference,
      minVisibility: cal.min_visibility, armVisibility: cal.arm_visibility, holdMs: cal.hold_ms,
      exposure: cal.exposure, environment: cal.environment, keyLight: cal.key_light, ambient: cal.ambient,
      readablePrint: cal.readable_print !== 0,
    });
    state.engine.resize(video.videoWidth, video.videoHeight);
    await state.engine.load(page.template);
    await state.engine.setTexture(page.colours[state.colour].texture);
    await startWorker();
  } catch {
    stop();
    return status('tryon.live.load_failed');
  }
  state.running = true;
  infer();
  requestAnimationFrame(render);
}

function startWorker() {
  state.worker = new Worker(page.static.worker, { type: 'module' });
  return new Promise((resolve, reject) => {
    state.worker.onmessage = ({ data }) => {
      if (data.type === 'ready') resolve(data.delegate);
      else if (data.type === 'error') reject(new Error(data.reason));
      else if (data.type === 'result') {
        state.busy = false;
        state.last = data;
        state.engine?.update(data, performance.now());
        guide(guidanceFor(data));
      }
    };
    state.worker.postMessage({ type: 'init', tracker: 'pose', bundleUrl: page.static.bundle, wasmBase: page.static.wasm,
      modelUrl: page.static.model, minConfidence: 0.5 });
  });
}

/** Inference loop: one frame in flight; the render loop never waits for it. */
async function infer() {
  if (!state.running) return;
  if (!state.busy && video.readyState >= 2) {
    state.busy = true;
    const bitmap = await createImageBitmap(video);
    state.worker?.postMessage({ type: 'frame', bitmap, time: performance.now() }, [bitmap]);
  }
  setTimeout(infer, 15);
}

function render(now) {
  if (!state.running) return;
  state.engine.render(now);
  requestAnimationFrame(render);
}

async function chooseColour(button) {
  document.querySelectorAll('[data-garment-colour]').forEach((b) => b.setAttribute('aria-pressed', String(b === button)));
  state.colour = Number(button.dataset.garmentColour);
  await state.engine?.setTexture(page.colours[state.colour].texture);
}

/** Camera picture + garment, mirrored like the screen, at the camera's own resolution; no page UI. */
async function snapshot() {
  if (!state.engine) return;
  const out = document.createElement('canvas');
  out.width = video.videoWidth;
  out.height = video.videoHeight;
  const context = out.getContext('2d');
  context.setTransform(-1, 0, 0, 1, out.width, 0);
  context.drawImage(video, 0, 0, out.width, out.height);
  state.engine.render(performance.now()); // fresh frame in the WebGL buffer before reading it
  context.drawImage(canvas, 0, 0, out.width, out.height);
  const blob = await new Promise((resolve) => out.toBlob(resolve, 'image/jpeg', 0.92));
  const file = new File([blob], 'tryanything-preview.jpg', { type: 'image/jpeg' });
  if (navigator.canShare?.({ files: [file] })) {
    try {
      await navigator.share({ files: [file] });
      return;
    } catch { /* the shopper closed the share sheet: fall back to a download */ }
  }
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = file.name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

function stop() {
  state.running = false;
  state.stream?.getTracks().forEach((track) => track.stop());
  state.stream = null;
  state.worker?.terminate();
  state.worker = null;
  state.engine?.dispose();
  state.engine = null;
  if ('speechSynthesis' in window) speechSynthesis.cancel();
  show('[data-garment-stage]', false);
  show('[data-garment-tools]', false);
  show('[data-garment-start]', true);
}

$('[data-garment-begin]')?.addEventListener('click', start);
$('[data-garment-stop]')?.addEventListener('click', stop);
$('[data-garment-snapshot]')?.addEventListener('click', snapshot);
document.querySelectorAll('[data-garment-colour]').forEach((b) => b.addEventListener('click', () => chooseColour(b)));
addEventListener('pagehide', stop);
