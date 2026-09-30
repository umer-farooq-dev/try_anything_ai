# ADR-025: Global, admin-managed languages and currencies (English/USD default)

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)
- **Supersedes:** ADR-019 (English, Urdu-ready, PKR default), roadmap D-13. **Extended by:** ADR-026, ADR-027

## Context
TryAnything AI launches worldwide, not only in Pakistan. Staff must add languages and currencies from the
control console without a deployment. The existing code already implements this model.

## Decision
- App `localization` owns `Language`, `Currency`, `CurrencyRate`, `Country`, `TranslationKey`, `Translation`
  and the singleton `LocalizationSettings` (models in `04` §13).
- Seeded defaults: language **English (`en`)**, currency **US dollar (`USD`, `$`)**. There is no country-,
  market- or language-specific branch in code (no hardcoded PKR, Urdu or Pakistan behaviour).
- Staff add, enable/disable and edit languages and currencies in the control console. Adding a language
  creates the locale; when switch `auto_translate` is on, machine translations are queued (ADR-026).
- UI text: every string is a `TranslationKey` (namespace + key + English source + declared placeholders).
  Translations are DRAFT until PUBLISHED; only PUBLISHED values are served. Missing translation →
  default language → English source. Placeholders must match the source before publish. Values are escaped on output (never HTML).
  CSV import/export for translators. Cache invalidated on publish.
- **Django's i18n engine is used for mechanics, the database for our text.** `LocaleMiddleware` +
  `i18n_patterns` (URL prefixes), `translation.activate()`, Django date/number formatting, and the `.po`
  catalogues shipped with Django and third-party packages (form/validation errors, allauth texts) are used
  as-is. `settings.LANGUAGES` = Django's full built-in list; the `Language.enabled` flag in the DB decides which
  are live (a disabled prefix → 404). Our own strings never live in project `.po` files (they would need a
  deploy per change) — they are `TranslationKey`/`Translation` rows. No `makemessages` for project code.
- Language has a generic `direction` (LTR/RTL) so any right-to-left language works when staff add one;
  templates use CSS logical properties. No specific language is planned.
- Language resolution: URL language prefix (ADR-026) → user `locale` → `ta_lang` cookie →
  `Accept-Language` among enabled languages → viewer country's `default_language` (ADR-027) → default language.
  Display currency: user `display_currency` → `ta_currency` cookie → viewer country's `default_currency` →
  default currency.
- Money: prices are always shown in the **offer's original currency**. When the viewer's display currency
  differs and a fresh, enabled `CurrencyRate` exists, an **estimated** converted price may be shown beside it,
  labelled "approx." with the rate time. Stale/missing rate → no conversion shown. Mixed currencies are never
  summed. Rates are entered by staff (no external rate provider in pilot).
- Plan prices are explicit `PlanPrice` rows per currency (no conversion). Invoice currency is immutable.
  Changing the default currency never rewrites existing prices, offers or invoices.
- API money shape unchanged: `{"amount":"49.99","currency":"USD"}`. Timestamps ISO 8601 UTC. Default user
  timezone `UTC`.

## Consequences
+ Worldwide-ready without deploys; no translation files in the repo. - Every UI string must be registered as a
key; missing keys fall back to English, which tests assert.

## Alternatives considered
Code message files (next-intl / gettext `.po`) (rejected: needs a deploy per language).
Automatic FX conversion from a rate provider (rejected for pilot: misleading prices, extra dependency).
