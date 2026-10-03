// @vitest-environment jsdom
// P10-T06: the Save button works for a first-time visitor (guest created once) and flips its state.
import { afterEach, describe, expect, it, vi } from 'vitest';

const json = (body, status = 200) => new Response(JSON.stringify(body), { status });
const noSubject = () => json({ error: { code: 'SUBJECT_REQUIRED', message: 'x' } }, 401);

describe('engagement', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    document.body.innerHTML = '';
  });

  it('creates a guest once, then saves the favorite', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(noSubject())
      .mockResolvedValueOnce(json({ id: 'gst_1' }))
      .mockResolvedValueOnce(json({ product: {} }, 201));
    vi.stubGlobal('fetch', fetchMock);
    const { asSubject } = await import('../../backend/static/storefront/js/engagement.js');
    await asSubject('/favorites', { method: 'POST', body: { product: 'prd_1' } });
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      '/api/v1/favorites',
      '/api/v1/guest/session',
      '/api/v1/favorites',
    ]);
  });

  it('the Save button flips to Saved', async () => {
    document.body.innerHTML =
      '<script id="i18n" type="application/json">{"saved.saved": "Saved", "saved.save": "Save"}</script>' +
      '<button data-favorite="prd_1" aria-pressed="false">Save</button>';
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(json({ product: {} }, 201)));
    await import('../../backend/static/storefront/js/engagement.js');
    const button = document.querySelector('[data-favorite]');
    button.click();
    await vi.waitFor(() => expect(button.getAttribute('aria-pressed')).toBe('true'));
    expect(button.textContent).toBe('Saved');
  });
});
