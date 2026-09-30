# ADR-027: Country availability — products are shown only where they ship

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)
- **Resolves:** OQ-10

## Context
Users are worldwide. A product whose merchant does not ship to the viewer's country must not be shown to that
viewer. Brands remain visible. Countries, like languages and currencies, are managed from the control console.

## Decision
- `localization.Country` (`04` §13): ISO 3166-1 alpha-2 code, name, enabled, optional default language and
  default currency (used for first-visit defaults). The full ISO list is seeded once as data; staff edit it.
- Shipping rules: `MerchantSource.ship_scope` WORLDWIDE | LISTED with `ship_countries` (list of country codes), set in
  the control console. `Offer.ship_countries` (nullable) overrides the source when a feed supplies per-product
  shipping. Effective ship countries = offer override, else the source's rule.
- **Viewer country** resolution: user `country` → `ta_country` cookie (country switcher) → edge geo header
  (name in env `GEO_COUNTRY_HEADER`, e.g. `CF-IPCountry`) → unknown. Only enabled countries count.
  Unknown country → catalog is not filtered and a banner asks the viewer to choose a country.
- **Availability rule:** a product is available in country C if it is PUBLISHED and has at least one non-stale
  offer whose effective ship countries include C. Implemented once as
  `catalog.selectors.available_in(queryset, country)` and used by every product list, search, suggest,
  home strips, sitemap, recommendations, favorites/looks display and try-on start.
- Unavailable product by direct link: web and API return **404** (web page says "not available in your
  country" and links to the brand); `/r/{token}` refuses offers that do not ship to the viewer's country.
- **Brands stay visible** everywhere (if ACTIVE). Brand/category counts are computed per country; a brand with
  nothing available in C shows its page with a "no products available in your country yet" message.
- Pages, API responses and caches vary by country (cache key: path, language, currency, country).

## Consequences
+ No dead-end clicks to merchants that cannot deliver. - One more cache dimension; shipping data quality
depends on sources and staff.

## Alternatives considered
Show everything with a "may not ship" label (rejected by founder). Hide brands too (rejected by founder).
