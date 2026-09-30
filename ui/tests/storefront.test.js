// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';

import { api, ApiError } from '../../backend/static/storefront/js/api.js';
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
