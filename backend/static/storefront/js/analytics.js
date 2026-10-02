// Analytics queue (P4-T06, docs/05 §2.11): page events from <body data-event>, Buy clicks; sent in batches of
// at most 50 to /events/batch. Without ANALYTICS consent only essential events (OUTBOUND_CLICK) are queued;
// the server applies the same rule.

const ESSENTIAL = new Set(['TRYON_QUALITY', 'OUTBOUND_CLICK']);
const BATCH = 50;
const body = document.body;
let allowed = body.dataset.analytics === 'on';
let queue = [];

function sessionId() {
  try {
    let id = sessionStorage.getItem('ta_sid');
    if (!id) sessionStorage.setItem('ta_sid', (id = crypto.randomUUID()));
    return id;
  } catch {
    return '';
  }
}

function deviceClass() {
  if (matchMedia('(max-width: 767px)').matches) return 'MOBILE';
  return matchMedia('(max-width: 1023px)').matches ? 'TABLET' : 'DESKTOP';
}

function csrfToken() {
  const cookie = document.cookie.split('; ').find((c) => c.startsWith('csrftoken='));
  return cookie ? decodeURIComponent(cookie.slice('csrftoken='.length)) : '';
}

/** Queue one event; non-essential events are dropped until consent is given. */
export function track(name, { product, brand, properties = {} } = {}) {
  if (!allowed && !ESSENTIAL.has(name)) return;
  queue.push({ event_id: crypto.randomUUID(), name, occurred_at: new Date().toISOString(), product, brand, properties });
  if (queue.length >= BATCH) flush();
}

function flush() {
  while (queue.length) {
    const events = queue.splice(0, BATCH);
    fetch('/api/v1/events/batch', {
      method: 'POST',
      keepalive: true, // survives navigation to the merchant
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
      body: JSON.stringify({ events, session_id: sessionId(), device_class: deviceClass() }),
    }).catch(() => {});
  }
}

document.addEventListener('ta:analytics-consent', (event) => {
  allowed = event.detail === true;
});
document.addEventListener('click', (event) => {
  if (event.target.closest('[data-outbound]')) {
    track('OUTBOUND_CLICK', { product: body.dataset.product, brand: body.dataset.brand, properties: { page_context: 'PDP' } });
    flush();
  }
});
addEventListener('pagehide', flush);
document.addEventListener('visibilitychange', () => document.visibilityState === 'hidden' && flush());

track(body.dataset.event || 'PAGE_VIEW', {
  product: body.dataset.product,
  brand: body.dataset.brand,
  properties: { language: document.documentElement.lang },
});
setTimeout(flush, 3000);
