# ADR-026: The whole website is translated — UI, catalog and content

- **Status:** ACCEPTED (machine-translation provider: DeepL or Google, chosen in the console — OQ-11 resolved 2026-10-01)
- **Date:** 2026-09-30
- **Deciders:** Founder (Muhammad Ali Shah)
- **Extends:** ADR-025. **Resolves:** OQ-9

## Context
The founder wants the entire website in every enabled language: UI text, brands, categories, products, plans,
legal/static pages and emails. Imported product text arrives in the source's language, and the catalog is too
large to translate by hand only.

## Decision
- **UI text:** `TranslationKey`/`Translation` (ADR-025).
- **Catalog and commercial text:** explicit per-language tables, one per owner model (`04` §3, §6, §13):
  `BrandTranslation (name, description)`, `CategoryTranslation (name)`, `ProductTranslation (title,
  description)`, `PlanTranslation (name, marketing)`. The base model keeps the **source text**; its language is
  `MerchantSource.content_language` for imported data, or the default language for staff-created data.
- **Pages and emails:** `content.ContentPage` (legal, bot, about, help …) and `content.EmailTemplate`, each with
  per-language versions edited in the control console. No page or email text lives in template files.
- Every translation row has `origin` (MANUAL, MACHINE), `status` (DRAFT, PUBLISHED), `source_hash` (sha256 of
  the source text it was made from) and `version`. Only PUBLISHED rows are served.
- **Machine translation:** `localization.providers.base.TranslationProvider.translate(texts, source_lang,
  target_lang)`, one implementation chosen in OQ-11, behind switch `auto_translate`. On create or when the source
  text changes (hash differs), a task in queue `default` creates MACHINE translations for every enabled language.
  `LocalizationSettings.auto_publish_machine` (default **false**) decides whether they publish directly or wait
  for staff review. MANUAL rows are never overwritten by MACHINE ones; when their source changes they are
  flagged `is_outdated` for review.
- **Fallback order** per field: requested language (PUBLISHED) → default language (PUBLISHED) → source text.
- **URLs:** one URL per language for SEO. Default language unprefixed (`/p/<slug>/`), other languages prefixed
  (`/fr/p/<slug>/`); slugs are language-independent. Every page emits `hreflang` alternates and a canonical;
  the sitemap lists every enabled language. The switcher changes the prefix and stores the choice.
- **Search:** `search_vector` is built from source text plus all PUBLISHED translations (PostgreSQL `simple`
  configuration + trigram), so a query in any enabled language matches.
- The API accepts `?lang=` (or `Accept-Language`) and returns translated fields with the same shapes.

## Consequences
+ Fully localized site without deploys; SEO per language. - Translation cost per product × language (MT
provider fees); review workload when auto-publish is off; more rows to cache.

## Alternatives considered
Generic key/value content table (rejected: no FK integrity, slow joins). django-modeltranslation columns per
language (rejected: needs a migration per new language, which breaks ADR-025).
