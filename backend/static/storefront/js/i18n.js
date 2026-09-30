// UI text for JS: read from <script id="i18n" type="application/json"> rendered by {% i18n_script %} (ADR-025).

/** @type {Record<string, string> | null} */
let catalog = null;

/**
 * @param {string} key  e.g. "guide.step_back"
 * @param {Record<string, string | number>} [params]
 * @returns {string}
 */
export function t(key, params = {}) {
  catalog ??= JSON.parse(document.getElementById('i18n')?.textContent || '{}');
  const text = catalog[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (match, name) => (name in params ? String(params[name]) : match));
}

/** Test hook: forget the parsed catalog. */
export function resetCatalog() {
  catalog = null;
}
