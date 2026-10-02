// Consent sheet (docs/07 F2/F3, P2-T11): ask once per purpose and policy version, record via /me/consents.
// Pages that use it render {% i18n_script 'consent' %} so the sheet text comes from the translation catalog.

import { api, ApiError } from './api.js';
import { t } from './i18n.js';

/** GET /me/consents, creating a guest subject first when the visitor has none (docs/05 §1.2). */
export async function consentState() {
  try {
    return await api('/me/consents');
  } catch (error) {
    if (!(error instanceof ApiError) || error.code !== 'SUBJECT_REQUIRED') throw error;
    await api('/guest/session', { method: 'POST', body: {} });
    return api('/me/consents');
  }
}

/**
 * Bootstrap modal asking for one purpose; resolves true on "Allow".
 * @param {string} purpose  e.g. "CAMERA_LIVE"
 * @param {string} version  policy version in force
 * @returns {Promise<boolean>}
 */
export function showSheet(purpose, version) {
  const bodyKey = `consent.sheet.body.${purpose.toLowerCase()}`;
  const body = t(bodyKey) === bodyKey ? t('consent.sheet.body.default') : t(bodyKey);
  const modal = document.createElement('div');
  modal.className = 'modal fade';
  modal.tabIndex = -1;
  modal.setAttribute('aria-labelledby', 'consent-sheet-title');
  modal.innerHTML = `<div class="modal-dialog modal-dialog-centered modal-fullscreen-sm-down"><div class="modal-content">
    <div class="modal-header"><h2 class="modal-title h5" id="consent-sheet-title"></h2></div>
    <div class="modal-body"><p class="mb-2" data-body></p><small class="text-muted" data-version></small></div>
    <div class="modal-footer"><button type="button" class="btn btn-outline-secondary" data-decline></button>
    <button type="button" class="btn btn-secondary btnhover" data-accept></button></div></div></div>`;
  modal.querySelector('#consent-sheet-title').textContent = t('consent.sheet.title');
  modal.querySelector('[data-body]').textContent = body;
  modal.querySelector('[data-version]').textContent = t('consent.sheet.policy', { version });
  modal.querySelector('[data-accept]').textContent = t('consent.sheet.accept');
  modal.querySelector('[data-decline]').textContent = t('consent.sheet.decline');
  document.body.append(modal);

  return new Promise((resolve) => {
    let accepted = false;
    const sheet = new window.bootstrap.Modal(modal);
    modal.querySelector('[data-accept]').addEventListener('click', () => {
      accepted = true;
      sheet.hide();
    });
    modal.querySelector('[data-decline]').addEventListener('click', () => sheet.hide());
    modal.addEventListener('hidden.bs.modal', () => {
      modal.remove();
      resolve(accepted);
    });
    sheet.show();
  });
}

/**
 * True when the subject has granted `purpose` for the policy version in force — asking first if needed.
 * @param {string} purpose
 * @param {{confirm?: (purpose: string, version: string) => Promise<boolean>}} [options]
 * @returns {Promise<boolean>}
 */
export async function ensureConsent(purpose, { confirm = showSheet } = {}) {
  const state = (await consentState()).find((item) => item.purpose === purpose);
  if (state?.up_to_date) return true;
  if (!state?.current_policy_version) return false; // not offered yet (no policy version published)
  if (!(await confirm(purpose, state.current_policy_version))) return false;
  await api('/me/consents', {
    method: 'POST',
    body: { purpose, granted: true, policy_version: state.current_policy_version },
  });
  return true;
}
