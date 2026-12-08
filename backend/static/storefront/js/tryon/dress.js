// Live dress try-on page (ADR-032, P13-T01 prototype): camera → pose in the vision worker → the garment layer drawn on
// the body every frame. Nothing leaves this device: frames go only to the worker, the garment comes from the brand.

import { t } from '../i18n.js';
import { anchors, cutout, placement } from './garment.js';
import { occlusionPolygons, torsoMesh } from './garment_engine.js';
import { OneEuro } from './smoothing.js';

const page = JSON.parse(document.getElementById('dress-page')?.textContent || '{}');
const $ = (selector) => document.querySelector(selector);
const video = /** @type {HTMLVideoElement} */ ($('[data-dress-video]'));
const canvas = /** @type {HTMLCanvasElement} */ ($('[data-dress-canvas]'));
const guide = $('[data-dress-guide]');
const show = (selector, visible) => $(selector)?.classList.toggle('d-none', !visible);
const fit = { ...page.fit };
const state = { stream: null, worker: null, last: null, busy: false, layer: null };
const TRACKED = [0, 11, 12, 13, 14, 23, 24]; // nose, shoulders, elbows, hips
const filters = TRACKED.map(() => [new OneEuro(page.smoothing), new OneEuro(page.smoothing)]);

/** Landmarks with the tracked points smoothed (steady when still, quick when moving). */
function smoothed(landmarks, now) {
  const points = landmarks.slice();
  TRACKED.forEach((index, i) => {
    const p = landmarks[index];
    if (p) points[index] = { ...p, x: filters[i][0].filter(p.x, now), y: filters[i][1].filter(p.y, now) };
  });
  return points;
}

/** Loads the variant's picture (the CDN allows cross-origin reads) and cuts it out once. */
async function loadLayer(url) {
  const image = new Image();
  image.crossOrigin = 'anonymous';
  image.referrerPolicy = 'no-referrer';
  image.src = url;
  await image.decode();
  const scale = Math.min(1, page.layer_max_px / Math.max(image.naturalWidth, image.naturalHeight));
  const layer = document.createElement('canvas');
  layer.width = Math.round(image.naturalWidth * scale);
  layer.height = Math.round(image.naturalHeight * scale);
  const context = layer.getContext('2d', { willReadFrequently: true });
  context.drawImage(image, 0, 0, layer.width, layer.height);
  const pixels = context.getImageData(0, 0, layer.width, layer.height);
  cutout(pixels.data, layer.width, layer.height, fit.tolerance);
  const points = anchors(pixels.data, layer.width, layer.height);
  context.putImageData(pixels, 0, 0);
  state.layer = points ? { canvas: layer, anchors: points } : null;
}

async function start() {
  try {
    state.stream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false,
    });
  } catch {
    if (guide) guide.textContent = t('tryon.live.permission_denied');
    return;
  }
  video.srcObject = state.stream;
  await video.play();
  show('[data-dress-start]', false);
  show('[data-dress-stage]', true);
  if (guide) guide.textContent = t('guide.starting');
  state.worker = new Worker(page.static.worker, { type: 'module' });
  state.worker.postMessage({ type: 'init', tracker: 'pose', bundleUrl: page.static.bundle, wasmBase: page.static.wasm,
    modelUrl: page.static.model, minConfidence: fit.visibility });
  state.worker.onmessage = ({ data }) => {
    if (data.type === 'ready') requestAnimationFrame(draw);
    else if (data.type === 'error' && guide) guide.textContent = t('tryon.live.load_failed');
    else if (data.type === 'result') {
      state.last = data;
      state.busy = false;
    }
  };
}

async function send() {
  if (state.busy || video.readyState < 2 || !state.worker) return;
  state.busy = true;
  const bitmap = await createImageBitmap(video);
  state.worker?.postMessage({ type: 'frame', bitmap, time: performance.now() }, [bitmap]);
}

function draw(now) {
  if (!state.stream) return;
  send();
  const w = (canvas.width = video.videoWidth);
  const h = (canvas.height = video.videoHeight);
  const context = canvas.getContext('2d');
  context.setTransform(-1, 0, 0, 1, w, 0); // mirror, like looking in a mirror
  context.drawImage(video, 0, 0, w, h);
  const landmarks = state.last?.found ? smoothed(state.last.landmarks, now) : null;
  const pieces = landmarks && state.layer ? placement(landmarks, w, h, fit, state.layer.anchors) : null;
  const mesh = landmarks && state.layer ? torsoMesh(landmarks, w, h, fit) : null;
  if (guide) guide.textContent = pieces ? '' : t('tryon.dress.show_body');
  if (!pieces) filters.flat().forEach((f) => f.reset());
  context.globalAlpha = fit.opacity;
  for (const { clip, matrix } of (pieces ?? []).slice(0, -1)) { // sleeves first; mesh replaces only the torso rectangle
    context.save();
    context.setTransform(...matrix);
    context.beginPath();
    clip.forEach(([x, y]) => context.lineTo(x, y));
    context.clip();
    context.drawImage(state.layer.canvas, 0, 0);
    context.restore();
  }
  // F5: deform the torso across a mesh so the print follows shoulder-to-hip width,
  // then put the user's arms back over the garment (camera pixels stay local).
  if (mesh && state.layer) {
    for (const cell of mesh.cells) {
      const source = cell.source.map(([u, v]) => [u * state.layer.canvas.width, v * state.layer.canvas.height]);
      const target = cell.target;
      const matrix = placementAffine(source, target);
      if (!matrix) continue;
      context.save();
      context.setTransform(...matrix);
      context.beginPath();
      context.moveTo(...source[0]);
      source.slice(1).forEach((point) => context.lineTo(...point));
      context.closePath();
      context.clip();
      context.drawImage(state.layer.canvas, 0, 0);
      context.restore();
    }
  }
  for (const polygon of occlusionPolygons(landmarks ?? [], w, h, fit.visibility)) {
    context.save();
    context.beginPath();
    polygon.forEach((point, index) => index ? context.lineTo(...point) : context.moveTo(...point));
    context.closePath();
    context.clip();
    context.setTransform(-1, 0, 0, 1, w, 0);
    context.drawImage(video, 0, 0, w, h);
    context.restore();
  }
  context.globalAlpha = 1;
  requestAnimationFrame(draw);
}

function placementAffine(from, to) {
  const [[x0, y0], [x1, y1], [x2, y2]] = from;
  const det = x0 * (y1 - y2) - y0 * (x1 - x2) + x1 * y2 - x2 * y1;
  if (Math.abs(det) < 1e-6) return null;
  const solve = (v0, v1, v2) => [
    (v0 * (y1 - y2) - y0 * (v1 - v2) + (v1 * y2 - v2 * y1)) / det,
    (x0 * (v1 - v2) - v0 * (x1 - x2) + (x1 * v2 - x2 * v1)) / det,
    (x0 * (y1 * v2 - y2 * v1) - y0 * (x1 * v2 - x2 * v1) + v0 * (x1 * y2 - x2 * y1)) / det,
  ];
  const [a, c, e] = solve(to[0][0], to[1][0], to[2][0]);
  const [b, d, f] = solve(to[0][1], to[1][1], to[2][1]);
  return [a, b, c, d, e, f];
}

function stop() {
  state.stream?.getTracks().forEach((track) => track.stop());
  state.stream = null;
  state.worker?.terminate();
  state.worker = null;
  state.busy = false;
  show('[data-dress-stage]', false);
  show('[data-dress-start]', true);
}

async function choose(button) {
  document.querySelectorAll('[data-dress-variant]').forEach((b) => b.setAttribute('aria-pressed', String(b === button)));
  await loadLayer(button.dataset.dressImage);
}

// Fit sliders (prototype): the founder tunes the numbers on a phone; P13-T09 moves them to the console.
document.querySelectorAll('[data-dress-fit]').forEach((input) => {
  input.addEventListener('input', async () => {
    fit[input.dataset.dressFit] = Number(input.value);
    if (input.dataset.dressFit === 'tolerance') await choose($('[data-dress-variant][aria-pressed="true"]'));
  });
});
document.querySelectorAll('[data-dress-variant]').forEach((b) => b.addEventListener('click', () => choose(b)));
$('[data-dress-begin]')?.addEventListener('click', start);
$('[data-dress-stop]')?.addEventListener('click', stop);
addEventListener('pagehide', stop);
const first = $('[data-dress-variant][aria-pressed="true"]');
if (first) choose(first).catch(() => guide && (guide.textContent = t('tryon.dress.no_layer')));
