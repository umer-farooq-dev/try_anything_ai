// Favorites and looks on the website (P10-T06): the same /favorites and /looks API the app uses. A visitor with
// no subject yet gets a guest session first (docs/05 §1.2). Limits come from the server; a guest over the limit
// sees the signup wall. Texts come from {% i18n_script 'saved' %}.

import { api, ApiError } from './api.js';
import { track } from './analytics.js';
import { t } from './i18n.js';
import { showSignupWall } from './signup_wall.js';

/** Call the API, creating a guest subject once when the visitor has none. */
export async function asSubject(path, options) {
  try {
    return await api(path, options);
  } catch (error) {
    if (!(error instanceof ApiError) || error.code !== 'SUBJECT_REQUIRED') throw error;
    await api('/guest/session', { method: 'POST', body: {} });
    return api(path, options);
  }
}

function say(key) {
  const box = document.querySelector('[data-engagement-msg]');
  if (!box) return;
  box.textContent = t(key);
  box.hidden = false;
}

function failed(error) {
  if (error instanceof ApiError && error.code === 'GUEST_LIMIT_SIGNUP_REQUIRED') return showSignupWall('limit');
  if (error instanceof ApiError && error.code === 'QUOTA_EXCEEDED') return say('saved.limit');
  return say('saved.error');
}

async function toggleFavorite(button) {
  const saved = button.getAttribute('aria-pressed') === 'true';
  const product = button.dataset.favorite;
  button.disabled = true;
  try {
    if (saved) await asSubject(`/favorites/${product}`, { method: 'DELETE' });
    else {
      await asSubject('/favorites', { method: 'POST', body: { product } });
      track('FAVORITE_ADD', { product, brand: button.dataset.brand });
    }
    button.setAttribute('aria-pressed', String(!saved));
    button.textContent = t(saved ? 'saved.save' : 'saved.saved');
  } catch (error) {
    failed(error);
  } finally {
    button.disabled = false;
  }
}

async function addToLook(form) {
  const data = new FormData(form);
  const product = form.dataset.addToLook;
  const look = String(data.get('look') || '');
  try {
    if (look) {
      const current = await asSubject(`/looks/${look}`);
      const items = current.items.map((item) => ({ product: item.product.id, variant: item.variant || '' }));
      if (!items.some((item) => item.product === product)) items.push({ product });
      await asSubject(`/looks/${look}`, { method: 'PATCH', body: { items } });
    } else {
      const title = String(data.get('title') || '').trim() || t('saved.untitled_look');
      await asSubject('/looks', { method: 'POST', body: { title, items: [{ product }] } });
    }
    track('LOOK_SAVE', { product, brand: form.dataset.brand });
    say('saved.look_added');
  } catch (error) {
    failed(error);
  }
}

document.addEventListener('click', async (event) => {
  const favorite = event.target.closest('[data-favorite]');
  if (favorite) return toggleFavorite(favorite);
  const remove = event.target.closest('[data-remove]');
  if (!remove) return;
  remove.disabled = true;
  try {
    if (remove.dataset.remove === 'favorite') await api(`/favorites/${remove.dataset.id}`, { method: 'DELETE' });
    if (remove.dataset.remove === 'look') await api(`/looks/${remove.dataset.id}`, { method: 'DELETE' });
    if (remove.dataset.remove === 'look-item') {
      const look = await api(`/looks/${remove.dataset.look}`);
      const items = look.items
        .filter((item) => item.product.id !== remove.dataset.id)
        .map((item) => ({ product: item.product.id, variant: item.variant || '' }));
      if (items.length) await api(`/looks/${remove.dataset.look}`, { method: 'PATCH', body: { items } });
      else await api(`/looks/${remove.dataset.look}`, { method: 'DELETE' });
    }
    location.reload();
  } catch (error) {
    remove.disabled = false;
    failed(error);
  }
});

document.addEventListener('submit', (event) => {
  const form = event.target.closest('[data-add-to-look]');
  if (!form) return;
  event.preventDefault();
  addToLook(form);
});
