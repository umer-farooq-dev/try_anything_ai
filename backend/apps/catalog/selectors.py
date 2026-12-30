"""Read side of the catalog: console selectors, ingestion lookups and the public catalog (P3-T10)."""

from datetime import timedelta
from typing import Any

from django.contrib.postgres.search import SearchQuery, SearchRank, TrigramWordSimilarity
from django.db.models import Count, Exists, F, OuterRef, Prefetch, Q, Subquery
from django.db.models.functions import JSONObject
from django.utils import timezone

from apps.localization.enums import TranslationStatus

from .enums import BrandStatus, DimensionKey, MediaView, ProductStatus, RightsStatus
from .models import (
    Brand,
    BrandCategory,
    BrandTranslation,
    Category,
    CategoryTranslation,
    DuplicateCandidate,
    Offer,
    Product,
    ProductMedia,
    ProductTranslation,
    SiteSetting,
    Variant,
)

SITEMAP_MAX = 45_000  # ponytail: one file per language under the 50k limit; split into pages past that


def site_settings() -> SiteSetting:
    row, _ = SiteSetting.objects.get_or_create(pk=1)
    return row


def console_brands(search: str = "", status: str = ""):
    rows = Brand.objects.annotate(product_count=Count("products")).order_by("name")
    if search := search.strip():
        rows = rows.filter(Q(name__icontains=search) | Q(slug__icontains=search))
    if status:
        rows = rows.filter(status=status)
    return rows


def console_categories() -> list:
    """The whole tree in path order, each with an `indent` prefix ("— " per level) for the console list."""
    rows = list(Category.objects.annotate(product_count=Count("products")).order_by("path"))
    for row in rows:
        row.indent = "— " * row.path.count("/")  # type: ignore[attr-defined]
    return rows


def console_products(search: str = "", status: str = "", brand: str = ""):
    rows = Product.objects.select_related("brand", "category").order_by("-first_seen_at", "-id")
    if search := search.strip():
        rows = rows.filter(Q(title__icontains=search) | Q(public_id=search) | Q(slug=search))
    if status:
        rows = rows.filter(status=status)
    if brand:
        rows = rows.filter(brand__public_id=brand)
    return rows


def console_product(public_id: str) -> Product | None:
    return (
        Product.objects.select_related("brand", "category", "primary_media")
        .prefetch_related("variants__offers", "media", "dimensions")
        .filter(public_id=public_id)
        .first()
    )


def category(public_id: str) -> Category | None:
    return Category.objects.select_related("parent").filter(public_id=public_id).first() if public_id else None


def brand(public_id: str) -> Brand | None:
    return Brand.objects.filter(public_id=public_id).first() if public_id else None


def category_by_path(path: str) -> Category | None:
    return Category.objects.filter(path=path).first()


def product_of_variants(*, source, source_variant_ids: list[str]) -> Product | None:
    """The product the other variants of a source product already belong to (imports group by it)."""
    if not source_variant_ids:
        return None
    variant = (
        Variant.objects.select_related("product")
        .filter(source=source, source_variant_id__in=source_variant_ids)
        .first()
    )
    return variant.product if variant else None


def offer_urls(*, source) -> list[str]:
    """The merchant pages of a source's current offers (price re-checks visit only these)."""
    return list(Offer.objects.filter(source=source).values_list("product_url", flat=True).distinct())


def source_media(*, source, pending_only: bool) -> list[ProductMedia]:
    """Showable images of a source's products; `pending_only` → not yet downloaded (size unknown)."""
    media = ProductMedia.objects.filter(product__variants__source=source, rights_status=RightsStatus.APPROVED)
    if pending_only:
        media = media.filter(width=0)
    return list(media.select_related("product").distinct().order_by("id"))


# --- Public read side (docs/05 §2.5): PUBLISHED products of ACTIVE brands only, available in the viewer's country
# (ADR-027); an unknown country (None) filters nothing.

TYPO_SIMILARITY = 0.5  # trigram word similarity: the fallback for misspelt queries (ADR-006)
SUGGEST_LIMIT = 8
HOMEPAGE_DEFAULTS = {  # P4-T09: edited in the console (Catalog → Home page)
    "show_categories": True,
    "show_featured_brands": True,
    "show_new_arrivals": True,
    "new_arrivals_count": 12,
    "hero_product": "",  # product slug; empty = the newest arrival
    "banners": [],  # [{title, text, link, image_url}], at most 3
    # ADR-041 home page: hero video, "how it works" step videos, big brand cards, best products per brand
    "hero_video_key": "",  # public-assets object key of an uploaded mp4/webm; empty = product picture collage
    "step_video_keys": ["", "", ""],  # one per "how it works" step; empty = the step's picture
    "show_how_it_works": True,
    "brand_cards_count": 6,  # brand cards shown when show_featured_brands is on (featured brands first)
    "show_brand_rails": True,
    "brand_rails_count": 4,  # brands that get a "best of" product row
    "brand_rail_products": 4,
}


def ships_to(country: str | None) -> Q:
    """Offers whose effective ship countries include `country`: the offer's own list (feed), else its source's
    rule (WORLDWIDE, or LISTED countries). ADR-027."""
    if not country:
        return Q()
    source_rule = Q(source__ship_scope="WORLDWIDE") | Q(source__ship_countries__contains=[country])
    return Q(ship_countries__contains=[country]) | (Q(ship_countries__isnull=True) & source_rule)


def _fresh_offers(country: str | None = None):
    rows = Offer.objects.filter(variant__product=OuterRef("pk"), variant__is_active=True, is_stale=False)
    return rows.filter(ships_to(country))


def available_in(rows, country: str | None):
    """docs/13 `catalog.selectors.available_in`: products with a fresh offer that ships to `country`."""
    return rows.filter(Exists(_fresh_offers(country))) if country else rows


def _listable(country: str | None = None):
    """Listable products with their `best` offer for the viewer (in stock first, then cheapest) and its `price`."""
    best = _fresh_offers(country).order_by("-in_stock", "amount", "id")
    offer = JSONObject(amount="amount", currency="currency", compare_at="compare_at_amount", in_stock="in_stock")
    rows = Product.objects.filter(status=ProductStatus.PUBLISHED, brand__status=BrandStatus.ACTIVE, merged_into=None)
    return (
        available_in(rows, country)
        .annotate(best=Subquery(best.values(json=offer)[:1]), price=Subquery(best.values("amount")[:1]))
        .select_related("brand", "category", "primary_media")
    )


def public_products(country: str | None = None):
    return _listable(country).prefetch_related(Prefetch("variants", queryset=Variant.objects.filter(is_active=True)))


def new_arrival_since(now=None):
    """docs/04: new = first seen within SiteSetting.new_arrival_days."""
    return (now or timezone.now()) - timedelta(days=site_settings().new_arrival_days)


def filter_products(rows, *, filters: dict, since=None, country: str | None = None):
    """Apply validated `/products` filters (docs/05 §2.5). → (rows, ordering)."""
    if brands := filters.get("brand"):
        rows = rows.filter(brand__slug__in=brands)
    if path := filters.get("category"):
        rows = rows.filter(Q(category__path=path) | Q(category__path__startswith=f"{path}/"))
    for name, field in (("color", "color_family__in"), ("size", "size_label__in")):
        if values := filters.get(name):
            variants = Variant.objects.filter(product=OuterRef("pk"), is_active=True, **{field: values})
            rows = rows.filter(Exists(variants))
    if genders := filters.get("gender"):
        rows = rows.filter(gender__in=genders)
    if modes := filters.get("tryon_mode"):
        rows = rows.filter(tryon_mode__in=modes)
    if filters.get("in_stock"):
        rows = rows.filter(Exists(_fresh_offers(country).filter(in_stock=True)))
    if filters.get("new_arrivals"):
        rows = rows.filter(first_seen_at__gte=since or new_arrival_since())
    low, high = filters.get("price_min"), filters.get("price_max")
    if low is not None or high is not None:  # in the offer's own currency: the API never converts (docs/05 §1.8)
        offers = _fresh_offers(country).filter(currency=filters["currency"])
        offers = offers.filter(amount__gte=low) if low is not None else offers
        offers = offers.filter(amount__lte=high) if high is not None else offers
        rows = rows.filter(Exists(offers))
    sort = filters.get("sort") or ("relevance" if filters.get("q") else "newest")
    orderings: dict[str, tuple[str, ...]] = {"price_asc": ("price", "id"), "price_desc": ("-price", "-id")}
    ordering = orderings.get(sort, ("-first_seen_at", "-id"))
    if query := (filters.get("q") or "").strip():
        search = SearchQuery(query, config="simple", search_type="websearch")
        rows = rows.annotate(
            rank=SearchRank(F("search_vector"), search), similarity=TrigramWordSimilarity(query, "title")
        )
        rows = rows.filter(Q(search_vector=search) | Q(similarity__gte=TYPO_SIMILARITY))
        if sort == "relevance":
            ordering = ("-rank", "-similarity", "-id")
    return rows, ordering


def public_product(slug: str, country: str | None = None) -> Product | None:
    """None (→ 404) when unknown or not available in the viewer's country (ADR-027)."""
    offers = Offer.objects.filter(ships_to(country), is_stale=False).order_by("-in_stock", "amount")
    fresh = Prefetch("offers", queryset=offers)
    return (
        _listable(country)
        .prefetch_related(
            Prefetch("variants", queryset=Variant.objects.filter(is_active=True).prefetch_related(fresh)),
            Prefetch("media", queryset=ProductMedia.objects.filter(rights_status=RightsStatus.APPROVED)),
        )
        .filter(slug=slug)
        .first()
    )


def public_brands(*, search: str = "", tier: str = "", letter: str = ""):
    rows = Brand.objects.filter(status=BrandStatus.ACTIVE).select_related("logo")
    if search := search.strip():
        rows = rows.filter(name__icontains=search)
    if tier:
        rows = rows.filter(tier=tier)
    if letter:
        rows = rows.filter(name__istartswith=letter)
    return rows


def public_brand(slug: str) -> Brand | None:
    return public_brands().filter(slug=slug).first()


# --- Translations for display (ADR-026): requested language → default language → source text


def _translated(model, owner_field: str, ids, languages: list[str], fields: tuple[str, ...]) -> dict[int, dict]:
    """owner id → {field: text} from PUBLISHED rows, the earliest language in `languages` winning per field."""
    rows = model.objects.filter(
        **{f"{owner_field}_id__in": list(ids)}, status=TranslationStatus.PUBLISHED, language__code__in=languages
    ).values(f"{owner_field}_id", "language__code", *fields)
    found: dict[int, dict] = {}
    for row in sorted(rows, key=lambda row: languages.index(row["language__code"])):
        texts = found.setdefault(row[f"{owner_field}_id"], {})
        for name in fields:
            if row[name] and name not in texts:
                texts[name] = row[name]
    return found


def localize(*, languages: list[str], products=(), brands=(), categories=()) -> None:
    """Swap the text of these instances for the viewer's language, in memory only: they are display copies for
    the public API and must never be saved. Three queries at most."""
    brands = {brand.pk: brand for brand in [*brands, *(product.brand for product in products)]}
    categories = {category.pk: category for category in [*categories, *(product.category for product in products)]}
    for objects, model, owner, fields in (
        ({product.pk: product for product in products}, ProductTranslation, "product", ("title", "description")),
        (brands, BrandTranslation, "brand", ("name", "description")),
        (categories, CategoryTranslation, "category", ("name",)),
    ):
        if not objects:
            continue
        for pk, texts in _translated(model, owner, objects, languages, fields).items():
            for name, text in texts.items():
                setattr(objects[pk], name, text)


def brand_categories(brand: Brand, languages: list[str] | None = None, country: str | None = None) -> list[dict]:
    """Categories the brand has listable products in, with live counts (per viewer country from P3-T15),
    minus those staff hid; BrandCategory.sort_order first, then path."""
    hidden = BrandCategory.objects.filter(brand=brand, is_visible=False).values("category_id")
    order = BrandCategory.objects.filter(brand=brand, category=OuterRef("category_id")).values("sort_order")[:1]
    rows = list(
        Product.objects.filter(pk__in=_listable(country).filter(brand=brand).values("pk"))
        .exclude(category_id__in=hidden)
        .values("category_id")
        .annotate(count=Count("id"), sort=Subquery(order))
        .values("count", "category_id", "category__public_id", "category__slug", "category__path", "category__name",
                "category__kind")
        .order_by(F("sort").asc(nulls_last=True), "category__path")
    )  # fmt: skip
    names = _translated(
        CategoryTranslation, "category", [row["category_id"] for row in rows], languages or [], ("name",)
    )
    for row in rows:
        row["category__name"] = names.get(row["category_id"], {}).get("name", row["category__name"])
    return rows


def category_tree(languages: list[str] | None = None) -> list[dict]:
    """Active categories as a tree (names in the viewer's language); an inactive category hides its subtree."""
    nodes: dict[int, dict[str, Any]] = {
        row.pk: {"id": row.public_id, "slug": row.slug, "path": row.path, "name": row.name, "kind": row.kind,
                 "children": [], "parent": row.parent_id}
        for row in Category.objects.filter(is_active=True).order_by("sort_order", "path")
    }  # fmt: skip
    for pk, texts in _translated(CategoryTranslation, "category", nodes, languages or [], ("name",)).items():
        nodes[pk]["name"] = texts["name"]
    roots = []
    for node in nodes.values():
        parent = node.pop("parent")
        if parent is None:
            roots.append(node)
        elif parent in nodes:
            nodes[parent]["children"].append(node)
    return roots


def suggest(query: str, country: str | None = None) -> dict:
    """Top 8: brands whose name starts with the query, then products by search rank."""
    brands = list(public_brands().filter(name__istartswith=query.strip())[:SUGGEST_LIMIT])
    rows, ordering = filter_products(public_products(country), filters={"q": query}, country=country)
    return {"brands": brands, "products": list(rows.order_by(*ordering)[: SUGGEST_LIMIT - len(brands)])}


def homepage_config() -> dict:
    return HOMEPAGE_DEFAULTS | site_settings().homepage_config


HOME_RANK_POOL = 200  # products per brand looked at when picking its best ones (ranked in memory)
SHOWCASE_CLASSES = ("ON_MODEL", "CLEAN_PRODUCT")  # a person wearing it first, then the product alone


def _showcase_media(product_ids: list[int]) -> dict[int, ProductMedia]:
    """product id → its best picture for a big card: worn on a person, never the garment's back (ADR-040)."""
    rows = ProductMedia.objects.filter(product_id__in=product_ids, rights_status=RightsStatus.APPROVED,
                                       image_class__in=SHOWCASE_CLASSES).exclude(view=MediaView.BACK)  # fmt: skip
    best: dict[int, ProductMedia] = {}
    for media in sorted(rows, key=lambda m: (SHOWCASE_CLASSES.index(m.image_class), m.sort_order, m.pk)):
        best.setdefault(media.product_id, media)
    return best


def home_brands(country: str | None, *, cards: int, rails: int, per_rail: int, scores=None,
                languages: list[str] | None = None) -> tuple[list[dict], list[dict]]:  # fmt: skip
    """ADR-041: big brand cards and "best of" rows. Brands: featured first (featured_rank), then those with the most
    products the viewer can buy. A brand's best products: highest `scores(product ids) → {id: score}` (popularity,
    supplied by the caller), then the newest. Cards are always shown for ACTIVE brands (ADR-027); products only when
    available in `country`."""
    listable = public_products(country)
    plain = Product.objects.filter(status=ProductStatus.PUBLISHED, brand__status=BrandStatus.ACTIVE, merged_into=None)
    counts = dict(available_in(plain, country).order_by().values("brand_id").annotate(n=Count("id"))
                  .values_list("brand_id", "n"))  # fmt: skip
    brands = sorted(public_brands(), key=lambda b: (not b.is_featured, b.featured_rank if b.featured_rank is not None
                                                    else 32767, -counts.get(b.pk, 0), b.name.lower()))  # fmt: skip
    wanted = brands[: max(cards, rails)]
    pools = {b.pk: list(listable.filter(brand=b).order_by("-first_seen_at", "-id")[:HOME_RANK_POOL]) for b in wanted}
    rank = scores([p.pk for pool in pools.values() for p in pool]) if scores else {}
    best: dict[int, list] = {}
    for brand in wanted:
        pool = sorted(pools[brand.pk], key=lambda p: -rank.get(p.pk, 0))  # stable: equal scores keep newest first
        best[brand.pk] = pool[: max(per_rail, 1)]
    picked = [p for rows in best.values() for p in rows]
    localize(languages=languages or [], products=picked, brands=wanted)
    pictures = _showcase_media([p.pk for p in picked])
    card_rows = []
    for brand in wanted[:cards]:
        cover = next((pictures[p.pk] for p in best[brand.pk] if p.pk in pictures), None)
        card_rows.append({"brand": brand, "count": counts.get(brand.pk, 0), "cover": cover,
                          "pictures": [pictures[p.pk] for p in best[brand.pk] if p.pk in pictures][:3]})  # fmt: skip
    rail_rows = [{"brand": b, "products": best[b.pk][:per_rail]} for b in wanted[:rails] if best[b.pk]]
    return card_rows, rail_rows


def home_showcase(products: list, limit: int = 8) -> list[ProductMedia]:
    """Pictures for the hero collage when no hero video is uploaded: one per product, people wearing it first."""
    pictures = _showcase_media([p.pk for p in products])
    chosen = [pictures[p.pk] for p in products if p.pk in pictures]
    chosen.sort(key=lambda m: SHOWCASE_CLASSES.index(m.image_class))
    return chosen[:limit]


def home(languages: list[str] | None = None, country: str | None = None) -> dict:
    """docs/08 Home: featured brands, new arrivals strip, root category tiles, banners — sections, hero and
    banners as set in the console (homepage_config); a hidden section comes back empty."""
    config = homepage_config()
    since = new_arrival_since()
    featured = []
    if config["show_featured_brands"]:
        featured = list(
            public_brands().filter(is_featured=True).order_by(F("featured_rank").asc(nulls_last=True), "name")
        )
    arrivals = []
    if config["show_new_arrivals"]:
        arrivals = list(
            public_products(country)
            .filter(first_seen_at__gte=since)
            .order_by("-first_seen_at", "-id")[: config["new_arrivals_count"]]
        )
    hero = public_products(country).filter(slug=config["hero_product"]).first() if config["hero_product"] else None
    hero = hero or (arrivals[0] if arrivals else None)
    localize(languages=languages or [], products=[*arrivals, *([hero] if hero else [])], brands=featured)
    categories = [node | {"children": []} for node in category_tree(languages)] if config["show_categories"] else []
    return {
        "featured_brands": featured,
        "new_arrivals": arrivals,
        "hero": hero,
        "categories": categories,
        "banners": config["banners"],
    }


def home_page(languages: list[str] | None = None, country: str | None = None, scores=None) -> dict:
    """ADR-041 website home: `home()` plus the hero video (or a collage of worn products), the three "how it works"
    step videos, big brand cards and each brand's best products — every section switched and sized in the console."""
    from apps.core import storage

    config = homepage_config()
    page = home(languages, country)
    cards: list[dict] = []
    rails: list[dict] = []
    if config["show_featured_brands"] or config["show_brand_rails"]:
        cards, rails = home_brands(
            country, cards=config["brand_cards_count"] if config["show_featured_brands"] else 0,
            rails=config["brand_rails_count"] if config["show_brand_rails"] else 0,
            per_rail=config["brand_rail_products"], scores=scores, languages=languages,
        )  # fmt: skip
    shown = [*page["new_arrivals"], *(p for row in rails for p in row["products"])]
    if page["hero"]:
        shown.insert(0, page["hero"])
    pictures = home_showcase(list(dict.fromkeys(shown)), limit=12)
    collage = [pictures[n::3] for n in range(3)] if len(pictures) >= 3 and not config["hero_video_key"] else []
    keys = (config["step_video_keys"] + ["", "", ""])[:3]
    steps = [{"number": n, "video": storage.public_url(key) if key else "",
              "picture": pictures[(n - 1) % len(pictures)] if pictures and not key else None}
             for n, key in enumerate(keys, 1)]  # fmt: skip
    return page | {
        "brand_cards": cards,
        "brand_rails": rails,
        "collage": collage,
        "hero_video": storage.public_url(config["hero_video_key"]) if config["hero_video_key"] else "",
        "steps": steps if config["show_how_it_works"] else [],
    }


def ids_by_public_id(*, products: set[str], brands: set[str]) -> tuple[dict[str, int], dict[str, int]]:
    """Analytics events name products/brands by public id; unknown ids are simply missing from the maps."""
    return (
        dict(Product.objects.filter(public_id__in=products).values_list("public_id", "id")),
        dict(Brand.objects.filter(public_id__in=brands).values_list("public_id", "id")),
    )


def sitemap_entries() -> dict:
    """Sitemap (P4-T08): every listable brand, active category and published product, with last change."""
    products = Product.objects.filter(
        status=ProductStatus.PUBLISHED, brand__status=BrandStatus.ACTIVE, merged_into=None
    ).order_by("id")
    return {
        "brands": list(public_brands().order_by("slug").values_list("slug", "updated_at")),
        "categories": list(Category.objects.filter(is_active=True).order_by("path").values_list("path", "updated_at")),
        "products": list(products.values_list("slug", "updated_at")[:SITEMAP_MAX]),
    }


def dimension_keys() -> list[str]:
    return list(DimensionKey.values)


def asset_candidates(*, brand=None, category=None, kinds: list[str]):
    """Published products of active brands whose category kind is switched on for 3D (bulk generation)."""
    rows = Product.objects.filter(status=ProductStatus.PUBLISHED, brand__status=BrandStatus.ACTIVE,
                                  merged_into=None, category__kind__in=kinds)  # fmt: skip
    if brand is not None:
        rows = rows.filter(brand=brand)
    if category is not None:
        rows = rows.filter(Q(category=category) | Q(category__path__startswith=category.path + "/"))
    return rows.select_related("category", "brand").order_by("id")


def product_source_ids(product) -> list[int]:
    """MerchantSource ids behind a product's variants (asset factory policy check)."""
    return list(Variant.objects.filter(product=product).values_list("source_id", flat=True).distinct())


def source_products(*, source):
    """Every product with a variant from this source (takedown F10)."""
    return Product.objects.filter(pk__in=Variant.objects.filter(source=source).values("product_id"))


def brand_live_product_count(brand: Brand) -> int:
    """Products of the brand not archived yet (what "archive all" would touch)."""
    return Product.objects.filter(brand=brand).exclude(status=ProductStatus.ARCHIVED).count()


def live_products_per_source() -> dict[int, int]:
    """source id → PUBLISHED products with a variant from it (console source health)."""
    rows = (
        Variant.objects.filter(product__status=ProductStatus.PUBLISHED)
        .values("source_id")
        .annotate(n=Count("product_id", distinct=True))
        .values_list("source_id", "n")
    )
    return dict(rows)


def console_brand_categories(brand: Brand) -> list[dict]:
    """Categories the brand has products in, with counts and the staff settings for its public page."""
    settings = {row.category_id: row for row in BrandCategory.objects.filter(brand=brand)}
    rows = list(
        Product.objects.filter(brand=brand)
        .values("category_id", "category__public_id", "category__path")
        .annotate(total=Count("id"), live=Count("id", filter=Q(status=ProductStatus.PUBLISHED)))
        .order_by("category__path")
    )
    for row in rows:
        setting = settings.get(row["category_id"])
        row["is_visible"] = setting.is_visible if setting else True
        row["sort_order"] = setting.sort_order if setting else None
    return rows


def source_state(*, source) -> dict:
    """ADR-028 snapshot of a source's catalog: product statuses and its offers' price/stock/staleness."""
    offers = Offer.objects.filter(source=source).values_list("public_id", "amount", "currency", "in_stock", "is_stale")
    return {
        "products": dict(source_products(source=source).values_list("public_id", "status")),
        "offers": {
            public_id: {"amount": str(amount), "currency": currency, "in_stock": in_stock, "is_stale": stale}
            for public_id, amount, currency, in_stock, stale in offers
        },
    }


def duplicate_candidates(status: str = "OPEN"):
    rows = DuplicateCandidate.objects.select_related(
        "primary_product__brand", "primary_product__primary_media", "duplicate_product__brand",
        "duplicate_product__primary_media",
    )  # fmt: skip
    return rows.filter(status=status) if status else rows


def duplicate_candidate(public_pk: int) -> DuplicateCandidate | None:
    return duplicate_candidates("").filter(pk=public_pk).first()


def merged_target(slug: str) -> Product | None:
    """A merged product's old slug → the product it was merged into (web 301, API 404 + details)."""
    row = Product.objects.filter(slug=slug).exclude(merged_into=None).select_related("merged_into").first()
    return row.merged_into if row else None


def offer_for_redirect(*, public_id: str, country: str | None) -> Offer | None:
    """F8: the offer behind a Buy link, if it still exists and ships to the viewer (unknown country passes)."""
    return (
        Offer.objects.filter(ships_to(country), public_id=public_id, variant__product__status=ProductStatus.PUBLISHED)
        .select_related("source")
        .first()
    )


def brand_ids_of(product_ids) -> dict[int, int]:
    """{product id: brand id} — analytics funnel rows (P10-T05)."""
    return dict(Product.objects.filter(pk__in=list(product_ids)).values_list("pk", "brand_id"))


def source_variants(*, source) -> list:
    """Variants of a source with their offer's product URL as `url` (P11-T05 source migration)."""
    url = Subquery(Offer.objects.filter(variant=OuterRef("pk"), source=source).values("product_url")[:1])
    return list(Variant.objects.filter(source=source).select_related("product").annotate(url=url))


def colors_of(product_ids) -> dict[int, set[str]]:
    """{product id: colour families of its active variants} (partner reports, P11-T02)."""
    colors: dict[int, set[str]] = {}
    rows = Variant.objects.filter(product_id__in=list(product_ids), is_active=True)
    for product_id, family in rows.values_list("product_id", "color_family"):
        colors.setdefault(product_id, set()).add(family)
    return colors


GARMENT_CLASSES = ("CLEAN_PRODUCT", "ON_MODEL")  # P8-T04 preference order


def garment_media(product, variant, view: str = "FRONT") -> ProductMedia | None:
    """P8-T04: the variant's best image for photo try-on — CLEAN_PRODUCT before ON_MODEL, the variant's own images
    before the product's, display rights approved. ADR-040: the front picture never uses a photo of the garment's
    back; view="BACK" returns only such a photo (None when the brand has none)."""
    rows = ProductMedia.objects.filter(
        Q(variant=None) | Q(variant=variant),
        product=product,
        rights_status=RightsStatus.APPROVED,
        image_class__in=GARMENT_CLASSES,
    )
    rows = rows.filter(view=MediaView.BACK) if view == MediaView.BACK else rows.exclude(view=MediaView.BACK)
    rank = GARMENT_CLASSES.index
    ranked = sorted(rows, key=lambda m: (m.variant_id is None, rank(m.image_class), m.sort_order, m.pk))
    return ranked[0] if ranked else None
