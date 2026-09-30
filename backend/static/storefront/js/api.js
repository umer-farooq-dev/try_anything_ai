// Same-origin JSON client for /api/v1 (docs/08 §2): session cookie, CSRF header, error envelope → ApiError.

/**
 * @typedef {Object} ErrorBody
 * @property {string} code
 * @property {string} message
 * @property {Object<string, string[]>} fields
 * @property {boolean} retryable
 * @property {string} trace_id
 * @property {Object} details
 */

export class ApiError extends Error {
  /** @param {number} status @param {{error?: ErrorBody} | null} body */
  constructor(status, body) {
    const error = body?.error;
    super(error?.message ?? `HTTP ${status}`);
    this.status = status;
    this.code = error?.code ?? 'INTERNAL_ERROR';
    this.fields = error?.fields ?? {};
    this.retryable = error?.retryable ?? status >= 500;
    this.traceId = error?.trace_id ?? '';
    this.details = error?.details ?? {};
  }
}

/** @returns {string} */
function csrfToken() {
  const cookie = document.cookie.split('; ').find((c) => c.startsWith('csrftoken='));
  return cookie ? decodeURIComponent(cookie.slice('csrftoken='.length)) : '';
}

/**
 * @param {string} path  e.g. "/meta"
 * @param {{method?: string, body?: unknown, idempotencyKey?: string}} [options]
 * @returns {Promise<any>}
 */
export async function api(path, { method = 'GET', body, idempotencyKey } = {}) {
  /** @type {Record<string, string>} */
  const headers = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (!['GET', 'HEAD'].includes(method)) headers['X-CSRFToken'] = csrfToken();
  if (idempotencyKey) headers['Idempotency-Key'] = idempotencyKey;
  const response = await fetch(`/api/v1${path}`, {
    method,
    headers,
    credentials: 'same-origin',
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, data);
  return data;
}
