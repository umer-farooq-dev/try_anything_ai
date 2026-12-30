// Dress photo try-on (P8-T09/T10, docs/07 F3): consent → camera with the body guide → countdown → photo → signed
// upload straight to private storage → job → private pictures: the front, and the back when the console asks for it
// (5-minute links). Colour switch reuses the same photo. The camera picture stays in this page until the shopper chooses "Use this photo".

import { api, ApiError } from '../api.js';
import { track } from '../analytics.js';
import { ensureConsent } from '../consent.js';
import { t } from '../i18n.js';
import { showSignupWall } from '../signup_wall.js';
import { Hold, bodyGuide, captureSize } from './bodyGuide.js';

const page = JSON.parse(document.getElementById('photo-page')?.textContent || '{}');
const $ = (selector) => document.querySelector(selector);
const video = /** @type {HTMLVideoElement} */ ($('[data-photo-video]'));
const status = $('[data-photo-status]');
const guideBox = $('[data-photo-guide]');
const show = (selector, visible) => $(selector)?.classList.toggle('d-none', !visible);
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function say(key, params) {
  if (status) status.textContent = key ? t(key, params) : '';
}

/** Spoken guide (Web Speech API, on the phone itself): the shopper stands ~2 m away and cannot read the screen. */
let spoken = '';
function speak(text) {
  if (!$('[data-photo-voice]')?.checked || !('speechSynthesis' in window) || text === spoken) return;
  spoken = text;
  speechSynthesis.cancel();
  const line = new SpeechSynthesisUtterance(text);
  line.lang = document.documentElement.lang || 'en';
  speechSynthesis.speak(line);
}

function failed(error) {
  if (error instanceof ApiError && error.code === 'GUEST_LIMIT_SIGNUP_REQUIRED') return showSignupWall('limit');
  if (error instanceof ApiError && ['QUOTA_EXCEEDED', 'ENTITLEMENT_DENIED'].includes(error.code)) {
    show('[data-photo-upgrade]', true);
    return say('tryon.photo.limit_reached');
  }
  if (error instanceof ApiError && error.code === 'FEATURE_DISABLED') return say('tryon.photo.busy');
  if (error instanceof ApiError && error.code === 'UNSUPPORTED_GARMENT') return say('tryon.photo.unsupported');
  return say('tryon.photo.error');
}

const state = { stream: null, worker: null, photo: null, upload: null, job: null, variant: page.variant };

async function startCamera() {
  if (!$('[data-photo-age]')?.checked) return say('tryon.photo.age_needed');
  const external = /** @type {HTMLInputElement | null} */ ($('[data-photo-external]'));
  if (external && !external.checked) return say('tryon.photo.external_needed', { company: external.dataset.photoExternal });
  if (!(await ensureConsent('PHOTO_UPLOAD'))) return say('tryon.photo.consent_needed');
  state.reuse = Boolean($('[data-photo-reuse]')?.checked) && (await ensureConsent('PHOTO_REUSE'));
  try {
    state.stream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: 'user', width: { ideal: 1920 }, height: { ideal: 1080 } },
      audio: false,
    });
  } catch {
    return say('tryon.live.permission_denied');
  }
  video.srcObject = state.stream;
  await video.play();
  show('[data-photo-start]', false);
  show('[data-photo-stage]', true);
  say('guide.starting');
  spoken = '';
  speak(t('tryon.photo.place_phone')); // first call inside the tap, so iOS allows speech
  state.worker = new Worker(page.static.worker, { type: 'module' });
  state.worker.postMessage({ type: 'init', tracker: 'pose', bundleUrl: page.static.bundle, wasmBase: page.static.wasm,
    modelUrl: page.static.model, minConfidence: page.rules.visibility });
  state.worker.onmessage = ({ data }) => {
    if (data.type === 'ready') loop();
    else if (data.type === 'error') say('tryon.live.load_failed');
    else if (data.type === 'result') state.last = data;
  };
}

async function loop() {
  const hold = new Hold(page.rules.hold_seconds);
  while (state.stream && !state.photo) {
    if (video.readyState >= 2) {
      const bitmap = await createImageBitmap(video);
      state.worker.postMessage({ type: 'frame', bitmap, time: performance.now() }, [bitmap]);
    }
    await sleep(100);
    const key = bodyGuide(state.last ?? null, page.rules);
    if (guideBox) guideBox.textContent = t(key || 'guide.hold_still');
    if (state.last && !window.speechSynthesis?.speaking) speak(t(key || 'guide.hold_still'));
    if (hold.update(key === '', performance.now())) {
      await countdown();
      return;
    }
  }
}

async function countdown() {
  for (let left = page.countdown; left > 0; left -= 1) {
    if (guideBox) guideBox.textContent = String(left);
    speak(String(left));
    await sleep(1000);
  }
  capture();
}

function capture() {
  const [width, height] = captureSize(video.videoWidth, video.videoHeight, page.capture.max_px);
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  canvas.getContext('2d').drawImage(video, 0, 0, width, height); // the raw frame: not mirrored
  canvas.toBlob((blob) => {
    state.photo = blob;
    const preview = /** @type {HTMLImageElement} */ ($('[data-photo-preview]'));
    if (preview) preview.src = URL.createObjectURL(blob);
    stopCamera();
    speak(t('tryon.photo.captured'));
    show('[data-photo-stage]', false);
    show('[data-photo-review]', true);
    track('VTON_CAPTURED', { product: page.product, brand: page.brand, properties: { mode: 'PHOTO_GENERATIVE' } });
  }, 'image/jpeg', page.capture.quality);
}

function stopCamera() {
  if (!state.photo && 'speechSynthesis' in window) speechSynthesis.cancel();
  state.stream?.getTracks().forEach((track_) => track_.stop());
  state.stream = null;
  state.worker?.terminate();
  state.worker = null;
}

function retake() {
  state.photo = null;
  state.last = null;
  show('[data-photo-review]', false);
  startCamera();
}

/** PUT with progress (fetch has no upload progress). */
function put(url, headers, blob) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open('PUT', url);
    Object.entries(headers).forEach(([name, value]) => {
      if (name.toLowerCase() !== 'content-length') request.setRequestHeader(name, value);
    });
    const bar = $('[data-photo-progress]');
    request.upload.onprogress = (event) => {
      if (bar && event.lengthComputable) bar.style.width = `${Math.round((100 * event.loaded) / event.total)}%`;
    };
    request.onload = () => (request.status < 300 ? resolve(null) : reject(new Error(`PUT ${request.status}`)));
    request.onerror = () => reject(new Error('PUT failed'));
    request.send(blob);
  });
}

async function poll(path, done) {
  const started = Date.now();
  for (;;) {
    const body = await api(path);
    if (done(body)) return body;
    await sleep(Date.now() - started < 60_000 ? 2000 : 5000); // docs/05 §2.7 polling guidance
  }
}

async function usePhoto() {
  show('[data-photo-review]', false);
  show('[data-photo-working]', true);
  say('tryon.photo.uploading');
  try {
    const created = await api('/tryon/uploads', {
      method: 'POST',
      body: { content_type: 'image/jpeg', bytes: state.photo.size, reuse_allowed: state.reuse },
    });
    await put(created.upload_url, created.upload_headers, state.photo);
    await api(`/tryon/uploads/${created.id}/complete`, { method: 'POST' });
    say('tryon.photo.checking');
    const checked = await poll(`/tryon/uploads/${created.id}`, (u) => u.status !== 'UPLOADED' && u.status !== 'PENDING_UPLOAD');
    if (checked.status !== 'VALIDATED') {
      show('[data-photo-working]', false);
      show('[data-photo-review]', true);
      return say(`tryon.photo.reject.${checked.reject_reason || 'POLICY'}`);
    }
    state.upload = created.id;
    state.photo = null; // the page keeps no copy once it is uploaded
    await runJob(() => api('/tryon/jobs', {
      method: 'POST',
      idempotencyKey: crypto.randomUUID(),
      body: { upload: state.upload, product: page.product, variant: state.variant },
    }));
  } catch (error) {
    show('[data-photo-working]', false);
    show('[data-photo-review]', Boolean(state.photo));
    failed(error);
  }
}

async function runJob(start) {
  show('[data-photo-working]', true);
  say('tryon.photo.working');
  const job = await start();
  state.job = job.id;
  const bar = $('[data-photo-progress]');
  const done = await poll(`/tryon/jobs/${job.id}`, (j) => {
    if (bar) bar.style.width = `${j.progress}%`;
    return !['QUEUED', 'RUNNING', 'POSTPROCESSING'].includes(j.status);
  });
  show('[data-photo-working]', false);
  if (done.status === 'SUCCEEDED' && done.result) {
    const box = $('[data-photo-results]');
    const urls = done.result.urls?.length ? done.result.urls : [done.result.url];
    const views = done.result.views ?? [];
    box.replaceChildren(...urls.map((url, index) => {
      const figure = document.createElement('figure');
      figure.className = 'photo-result-item';
      const image = document.createElement('img');
      image.className = 'photo-result';
      image.alt = box.dataset.alt || '';
      image.src = url;
      figure.append(image);
      if (urls.length > 1) {
        const caption = document.createElement('figcaption');
        caption.className = 'small text-muted mt-1';
        caption.textContent = t(`tryon.photo.view.${views[index] || 'FRONT'}`);
        figure.append(caption);
      }
      return figure;
    }));
    state.result = done.result.id;
    show('[data-photo-result]', true);
    say('');
    track('VTON_RESULT_VIEWED', { product: page.product, brand: page.brand, properties: { mode: 'PHOTO_GENERATIVE' } });
    return;
  }
  const guidance = { UNSUPPORTED_POSE: 'tryon.photo.pose', UNSUPPORTED_GARMENT: 'tryon.photo.unsupported',
    INVALID_INPUT: 'tryon.photo.pose' };
  say(guidance[done.error_code] ?? 'tryon.photo.error');
  show('[data-photo-start]', true);
}

async function switchColour(button) {
  document.querySelectorAll('[data-photo-variant]').forEach((b) => b.setAttribute('aria-pressed', 'false'));
  button.setAttribute('aria-pressed', 'true');
  state.variant = button.dataset.photoVariant;
  if (!state.job) return;
  show('[data-photo-result]', false);
  try {
    await runJob(() => api(`/tryon/jobs/${state.job}/variant`, {
      method: 'POST', idempotencyKey: crypto.randomUUID(), body: { variant: state.variant },
    }));
  } catch (error) {
    show('[data-photo-working]', false);
    failed(error);
  }
}

async function deletePhoto() {
  try {
    if (state.upload) await api(`/tryon/uploads/${state.upload}`, { method: 'DELETE' });
    state.upload = state.job = state.result = null;
    show('[data-photo-result]', false);
    show('[data-photo-start]', true);
    say('tryon.photo.deleted');
  } catch (error) {
    failed(error);
  }
}

$('[data-photo-begin]')?.addEventListener('click', startCamera);
$('[data-photo-retake]')?.addEventListener('click', retake);
$('[data-photo-use]')?.addEventListener('click', usePhoto);
$('[data-photo-delete]')?.addEventListener('click', deletePhoto);
$('[data-photo-cancel]')?.addEventListener('click', () => {
  stopCamera();
  show('[data-photo-stage]', false);
  show('[data-photo-start]', true);
});
document.querySelectorAll('[data-photo-variant]').forEach((button) => {
  button.addEventListener('click', () => switchColour(button));
});
addEventListener('pagehide', stopCamera);
