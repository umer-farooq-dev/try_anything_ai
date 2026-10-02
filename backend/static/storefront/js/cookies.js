// Analytics consent banner (P4-T07, docs/09): the answer is a ConsentRecord for ANALYTICS; until it is "yes"
// only essential events are sent (analytics.js reads the same /me/consents state).

import { api } from './api.js';
import { consentState } from './consent.js';

const banner = document.querySelector('[data-cookie-banner]');

banner?.addEventListener('click', async (event) => {
  const button = event.target.closest('[data-consent]');
  if (!button) return;
  const granted = button.dataset.consent === 'true';
  banner.querySelectorAll('button').forEach((b) => (b.disabled = true));
  try {
    const state = (await consentState()).find((item) => item.purpose === 'ANALYTICS');
    await api('/me/consents', {
      method: 'POST',
      body: { purpose: 'ANALYTICS', granted, policy_version: state?.current_policy_version ?? '' },
    });
    document.dispatchEvent(new CustomEvent('ta:analytics-consent', { detail: granted }));
    banner.remove();
  } catch {
    banner.querySelectorAll('button').forEach((b) => (b.disabled = false));
  }
});
