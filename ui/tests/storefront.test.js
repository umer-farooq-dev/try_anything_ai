// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';

import { api, ApiError } from '../../backend/static/storefront/js/api.js';
import { ensureConsent } from '../../backend/static/storefront/js/consent.js';
import { resetCatalog, t } from '../../backend/static/storefront/js/i18n.js';
import { formatMoney } from '../../backend/static/storefront/js/money.js';

const currencies = {
  USD: { symbol: '$', minor_units: 2, symbol_position: 'BEFORE' },
  EUR: { symbol: '€', minor_units: 2, symbol_position: 'AFTER' },
  JPY: { symbol: '¥', minor_units: 0, symbol_position: 'BEFORE' },
};

describe('money', () => {
  it('P1-T08 formats like the server: symbol position and minor units', () => {
    expect(formatMoney({ amount: '1299.9', currency: 'USD' }, { locale: 'en', currencies })).toBe('$1,299.90');
    expect(formatMoney({ amount: '10', currency: 'EUR' }, { locale: 'en', currencies })).toBe('10.00\u00a0€');
    expect(formatMoney({ amount: '1234.5', currency: 'JPY' }, { locale: 'en', currencies })).toBe('¥1,235');
  });
});

describe('i18n', () => {
  afterEach(() => {
    document.body.innerHTML = '';
    resetCatalog();
  });

  it('P1-T08 reads the rendered catalog and fills placeholders', () => {
    document.body.innerHTML = '<script id="i18n" type="application/json">{"money.approx": "approx. {amount}"}</script>';
    expect(t('money.approx', { amount: '€9' })).toBe('approx. €9');
    expect(t('missing.key')).toBe('missing.key');
  });
});

describe('api', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('P1-T08 sends CSRF + idempotency headers and returns JSON', async () => {
    document.cookie = 'csrftoken=tok123';
    const fetchMock = vi.fn().mockResolvedValue(new Response('{"ok":true}', { status: 201 }));
    vi.stubGlobal('fetch', fetchMock);
    await expect(api('/tryon/jobs', { method: 'POST', body: { a: 1 }, idempotencyKey: 'k1' })).resolves.toEqual({ ok: true });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/v1/tryon/jobs');
    expect(init.headers['X-CSRFToken']).toBe('tok123');
    expect(init.headers['Idempotency-Key']).toBe('k1');
    expect(init.credentials).toBe('same-origin');
  });

  it('P1-T08 normalizes the error envelope into ApiError', async () => {
    const body = { error: { code: 'QUOTA_EXCEEDED', message: 'Limit reached', fields: {}, retryable: false, trace_id: 't1', details: {} } };
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 429 })));
    const error = await api('/tryon/sessions', { method: 'POST' }).catch((e) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect([error.status, error.code, error.message, error.traceId]).toEqual([429, 'QUOTA_EXCEEDED', 'Limit reached', 't1']);
  });
});

describe('consent', () => {
  afterEach(() => vi.unstubAllGlobals());

  const json = (body, status = 200) => new Response(JSON.stringify(body), { status });
  const state = (overrides) => [{ purpose: 'CAMERA_LIVE', current_policy_version: 'v1', up_to_date: false, ...overrides }];

  it('P2-T11 skips the sheet when consent is already up to date', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(state({ up_to_date: true })));
    vi.stubGlobal('fetch', fetchMock);
    const confirm = vi.fn();
    await expect(ensureConsent('CAMERA_LIVE', { confirm })).resolves.toBe(true);
    expect(confirm).not.toHaveBeenCalled();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('P2-T11 asks, then records the grant against the version in force', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(json(state())).mockResolvedValueOnce(json({}, 201));
    vi.stubGlobal('fetch', fetchMock);
    await expect(ensureConsent('CAMERA_LIVE', { confirm: async () => true })).resolves.toBe(true);
    const [url, init] = fetchMock.mock.calls[1];
    expect(url).toBe('/api/v1/me/consents');
    expect(JSON.parse(init.body)).toEqual({ purpose: 'CAMERA_LIVE', granted: true, policy_version: 'v1' });
  });

  it('P2-T11 declining records nothing; a guest subject is created when missing', async () => {
    const missing = { error: { code: 'SUBJECT_REQUIRED', message: '', fields: {}, retryable: false, trace_id: '', details: {} } };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json(missing, 401))
      .mockResolvedValueOnce(json({ id: 'gst_1' }))
      .mockResolvedValueOnce(json(state()));
    vi.stubGlobal('fetch', fetchMock);
    await expect(ensureConsent('CAMERA_LIVE', { confirm: async () => false })).resolves.toBe(false);
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual(['/api/v1/me/consents', '/api/v1/guest/session', '/api/v1/me/consents']);
  });
});
