# ADR-011: Allowed-source ingestion with Scrapy; polite schedules

- **Status:** ACCEPTED
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)

## Context
Founder wants to start with free scraping, then move brands to partner APIs. Legal and anti-bot realities apply.

## Decision
- Source priority: PARTNER_API > BRAND_API > AFFILIATE_FEED > ALLOWED_SCRAPE > MANUAL.
- A source may run only if `status=ACTIVE` and `SourcePolicy.approved_at` set and not expired.
- Scrapy settings (mandatory): `ROBOTSTXT_OBEY=True`, `AUTOTHROTTLE_ENABLED=True`,
  `CONCURRENT_REQUESTS_PER_DOMAIN` = source.max_concurrency (default 1, max 2), `DOWNLOAD_DELAY` ≥ 2 s,
  honest `USER_AGENT` = `TryAnythingBot/1.0 (+https://<domain>/bot)`, HTTP cache for dev only.
- scrapy-playwright only for pages listed in source config as JS-rendered.
- extruct for JSON-LD/microdata `Product`/`Offer` first; CSS/XPath selectors second.
- Schedules (minimum intervals): price/stock 15–30 min (only if policy allows), new arrivals 1–6 h, full daily,
  media health weekly.
- Auto-pause: ≥20% 403/429 in a run or 3 consecutive failed runs → `PAUSED` + alert. Never bypass.
- Spiders emit normalized `RawProductItem`; pipeline stores immutable `SourceProductRecord`, then services upsert.

## Consequences
+ Legal posture supports later partnerships. - Some brands will not be scrapeable → feeds/partnership/manual.

## Alternatives considered
Per-minute cron scraping (rejected), headless-browser-for-everything (rejected: cost, detectability).
