# ADR-041: Home page showcase (hero video, how it works, brand cards, best products per brand)

- **Status:** ACCEPTED (founder, 2026-12-30: "pora home page setup kro")
- **Date:** 2026-12-30
- **Extends:** ADR-037 (original storefront: live-demo hero, Try-On Stories/video, category cards, product rails),
  P4-T09 (`SiteSetting.homepage_config`). Additive only: no shipped field, endpoint or key is removed; the public
  `/home` API (`catalog.selectors.home`) is unchanged.

## Context
The home page showed a single product picture, small brand-name tiles and a product grid. The founder wants a page
like current AI fashion products: a moving video at the top, small cards that show how the try-on works, big
picture cards for every brand, and each brand's best products below.

## Decision
Website home (`catalog.selectors.home_page`), in this order, every section switched and sized in Catalog → Home page:

1. **Hero stage** — dark full-width panel with the existing hero texts and two buttons ("Try it on live" → the hero
   product's live try-on, or its page when it has none; "Shop brands"). Background: an uploaded video
   (`hero_video_key`) or, without one, a slowly moving collage of up to 12 product pictures (people wearing them
   first, never a garment's back photo, ADR-040).
2. **How it works** (`show_how_it_works`) — three step cards; each plays an uploaded video (`step_video_keys[i]`)
   or shows a product picture with a drawn hint. Step texts are translation keys (`site.home.step*`).
3. **Banners** — unchanged (P4-T09).
4. **Brand cards** (`show_featured_brands`, now drawn as big picture cards; `brand_cards_count` 1–24, default 6) —
   ACTIVE brands, featured first (`featured_rank`), then by the number of products the viewer can buy. Cover: the
   best picture of the brand's best product; brands without a buyable product still get a card (ADR-027).
5. **Best of each brand** (`show_brand_rails`, `brand_rails_count` 1–12 default 4, `brand_rail_products` 2–12
   default 4) — a brand's products available in the viewer's country, ranked by
   `analytics.selectors.popularity` (views + saves, last 30 days), then newest.
6. Categories, Picked for you, New arrivals — unchanged.

Videos: staff upload MP4 or WebM (checked by content, ≤ 30 MB) to the `public-assets` bucket, served via the CDN;
the CSP `media-src` allows the CDN origin. Replaced or removed videos are deleted after the change commits. The
videos play muted on a loop, only while on screen, and never for viewers who ask for reduced motion.

`homepage_config` gains: `hero_video_key`, `step_video_keys` (3), `show_how_it_works`, `show_brand_rails`,
`brand_cards_count`, `brand_rails_count`, `brand_rail_products` (defaults in `HOMEPAGE_DEFAULTS`).

## Consequences
No migration (JSON settings). The page needs no new JavaScript beyond a small module that pauses off-screen videos.
Popularity comes from the existing daily funnel, so new sites rank by newest until there is traffic.

## Alternatives considered
- Video by external URL: rejected; the CSP would have to allow any host and links break silently.
- A separate brand cover image field: deferred; the best product picture is always current and needs no upkeep.
