// Checkout return (docs/07 F7 step 2): paid access starts with the provider's webhook, so poll
// /me/entitlements until the plan is a paid one; after a minute, point to the billing page instead.

import { api } from './api.js';

const box = document.querySelector('[data-billing-return]');
const POLL_MS = 2000;
const GIVE_UP_MS = 60000;
const started = Date.now();

function show(name) {
  box.querySelectorAll('[data-waiting]').forEach((el) => el.classList.toggle('d-none', name !== 'waiting'));
  box.querySelector('[data-done]').classList.toggle('d-none', name !== 'done');
  box.querySelector('[data-slow]').classList.toggle('d-none', name !== 'slow');
}

async function poll() {
  try {
    const state = await api('/me/entitlements');
    if (state.plan?.audience === 'PAID') {
      show('done');
      return;
    }
  } catch {
    // keep waiting; the network or the server may recover
  }
  if (Date.now() - started > GIVE_UP_MS) show('slow');
  else setTimeout(poll, POLL_MS);
}

if (box) poll();
