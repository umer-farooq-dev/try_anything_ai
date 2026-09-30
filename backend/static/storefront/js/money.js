// Display-only money formatting that mirrors localization.services.format_amount (ADR-025). Never used for math.

const NBSP = ' ';

/**
 * @typedef {{symbol: string, minor_units: number, symbol_position: 'BEFORE' | 'AFTER'}} CurrencyInfo
 * @param {{amount: string, currency: string}} money  API money shape
 * @param {{locale: string, currencies: Record<string, CurrencyInfo>}} options  currencies from /bootstrap
 * @returns {string}
 */
export function formatMoney(money, { locale, currencies }) {
  const currency = currencies[money.currency];
  if (!currency) return `${money.amount} ${money.currency}`;
  const number = new Intl.NumberFormat(locale, {
    minimumFractionDigits: currency.minor_units,
    maximumFractionDigits: currency.minor_units,
  }).format(Number(money.amount));
  return currency.symbol_position === 'BEFORE' ? `${currency.symbol}${number}` : `${number}${NBSP}${currency.symbol}`;
}
