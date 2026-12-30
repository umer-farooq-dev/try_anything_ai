"""Write side of the catalog. Every staff change is audited; product status moves only through PRODUCT_STATES."""

import hashlib
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Any

from django.contrib.postgres.search import TrigramSimilarity
from django.db import connection, transaction
from django.db.models import DateTimeField, Exists, ExpressionWrapper, F, OuterRef, Q, Value
from django.db.models.functions import Concat, Substr
from django.utils import timezone
from django.utils.text import slugify

from apps.core import storage
from apps.core.exceptions import DomainError
from apps.core.models import new_public_id
from apps.core.services import record_audit
from apps.core.state import StateMachine
from apps.localization import selectors as l10n
from apps.localization.services import request_translation

from . import quality, selectors
from .enums import (
    BrandStatus,
    BrandTier,
    CategoryKind,
    DimensionSource,
    DuplicateReason,
    DuplicateStatus,
    GarmentType,
    Gender,
    ImageClass,
    MediaRole,
    MediaView,
    ProductStatus,
    RightsStatus,
    TryOnMode,
    UnpublishedReason,
)
from .models import (
    Brand,
    BrandCategory,
    Category,
    DuplicateCandidate,
    Offer,
    Product,
    ProductDimension,
    ProductMedia,
    SiteSetting,
    Variant,
)
from .schemas import NormalizedProduct

S = ProductStatus
# docs/06 Product
PRODUCT_STATES = StateMachine(
    {
        S.IMPORTED: {S.VALIDATED, S.REVIEW},
        S.VALIDATED: {S.PUBLISHED, S.REVIEW},
        S.REVIEW: {S.PUBLISHED, S.ARCHIVED},
        S.PUBLISHED: {S.STALE, S.ARCHIVED},
        S.STALE: {S.PUBLISHED, S.ARCHIVED},
        S.ARCHIVED: {S.REVIEW},
    },
    action_prefix="product",
)
# The moves staff make by hand in the console (approve, reject, archive, restore); the rest are automatic.
STAFF_TRANSITIONS: dict[str, list[str]] = {
    S.REVIEW: [S.PUBLISHED, S.ARCHIVED],
    S.PUBLISHED: [S.ARCHIVED],
    S.STALE: [S.ARCHIVED],
    S.ARCHIVED: [S.REVIEW],
}
STAFF_BRAND_STATUSES = (BrandStatus.DRAFT, BrandStatus.ACTIVE, BrandStatus.HIDDEN)  # TAKEN_DOWN: takedown flow


def _invalid(field: str, code: str = "invalid") -> DomainError:
    return DomainError("VALIDATION_ERROR", fields={field: [code]})


def _audit(action: str, obj, actor, *, before=None, after=None, request=None) -> None:
    record_audit(
        action=action,
        target_type=obj._meta.label_lower,
        target_public_id=getattr(obj, "public_id", ""),
        actor=actor,
        before=before,
        after=after,
        request=request,
    )


# --- Brands


@transaction.atomic
def save_brand(
    *,
    name: str,
    slug: str,
    country: str,
    tier: str,
    status: str,
    is_featured: bool,
    featured_rank: int | None,
    description: str,
    brand: Brand | None = None,
    actor=None,
    request=None,
) -> Brand:
    """Create (brand=None) or edit. TAKEN_DOWN is set only by the takedown flow (F10) and kept here."""
    name, slug, country = name.strip(), slugify(slug or name), country.strip().upper()
    if not name or not slug:
        raise _invalid("name")
    if tier not in BrandTier.values:
        raise _invalid("tier", "invalid_choice")
    if country and not l10n.country_exists(country):
        raise _invalid("country", "unknown_country")
    taken_down = brand is not None and brand.status == BrandStatus.TAKEN_DOWN
    if not taken_down and status not in STAFF_BRAND_STATUSES:
        raise _invalid("status", "invalid_choice")
    if Brand.objects.filter(slug=slug).exclude(pk=brand.pk if brand else 0).exists():
        raise DomainError("ALREADY_EXISTS", fields={"slug": ["already_exists"]})
    brand = brand or Brand()
    before = {"name": brand.name, "slug": brand.slug, "status": brand.status, "tier": brand.tier}
    created_or_text_changed = (brand.name, brand.description) != (name, description.strip())
    brand.name, brand.slug, brand.country, brand.tier = name, slug, country, tier
    brand.status = brand.status if taken_down else status
    brand.is_featured, brand.featured_rank = is_featured, featured_rank if is_featured else None
    brand.description = description.strip()
    brand.save()
    if before["name"] and before["name"] != name:
        refresh_search(brand=brand)
    if created_or_text_changed:
        request_translation("brand", [brand.public_id])
    after = {"name": name, "slug": slug, "status": brand.status, "tier": tier}
    _audit("brand.saved", brand, actor, before=before, after=after, request=request)
    return brand


def save_brand_category(
    *, brand: Brand, category: Category, is_visible: bool, sort_order: int, actor=None, request=None
) -> BrandCategory:
    """Whether (and where) a category shows on the brand's public page (docs/05 `/brands/{slug}`)."""
    row, _ = BrandCategory.objects.update_or_create(
        brand=brand, category=category, defaults={"is_visible": is_visible, "sort_order": sort_order}
    )
    _audit("brand.category_set", brand, actor,
           after={"category": category.path, "is_visible": is_visible, "sort_order": sort_order},
           request=request)  # fmt: skip
    return row


# --- Categories


@transaction.atomic
def save_category(
    *,
    name: str,
    slug: str,
    parent: Category | None,
    kind: str,
    garment_type: str,
    default_tryon_mode: str,
    sort_order: int,
    is_active: bool,
    category: Category | None = None,
    actor=None,
    request=None,
) -> Category:
    """Create or edit; keeps the materialised `path` of the category and all its descendants in step."""
    name, slug = name.strip(), slugify(slug or name)
    if not name or not slug:
        raise _invalid("name")
    if kind not in CategoryKind.values or garment_type not in GarmentType.values:
        raise _invalid("kind", "invalid_choice")
    if default_tryon_mode not in TryOnMode.values:
        raise _invalid("default_tryon_mode", "invalid_choice")
    old_path = category.path if category else ""
    if category and parent and (parent.pk == category.pk or parent.path.startswith(old_path + "/")):
        raise _invalid("parent", "cycle")  # a category cannot move under itself
    path = f"{parent.path}/{slug}" if parent else slug
    if len(path) > 255:
        raise _invalid("slug", "too_long")
    if Category.objects.filter(path=path).exclude(pk=category.pk if category else 0).exists():
        raise DomainError("ALREADY_EXISTS", fields={"slug": ["already_exists"]})
    category = category or Category()
    category.parent, category.name, category.slug, category.path = parent, name, slug, path
    category.kind, category.garment_type, category.default_tryon_mode = kind, garment_type, default_tryon_mode
    category.sort_order, category.is_active = sort_order, is_active
    renamed = category.pk is not None and Category.objects.filter(pk=category.pk).exclude(name=name).exists()
    category.save()
    if renamed:
        refresh_search(category=category)
    if renamed or old_path == "":
        request_translation("category", [category.public_id])
    if old_path and old_path != path:
        Category.objects.filter(path__startswith=old_path + "/").update(
            path=Concat(Value(path), Substr("path", len(old_path) + 1))
        )
    _audit("category.saved", category, actor, before={"path": old_path}, after={"path": path}, request=request)
    return category


# --- Search (ADR-006): maintained by the services that change the text, not by triggers


_SEARCH_SQL = """
UPDATE catalog_product p SET search_vector =
    setweight(to_tsvector('simple', p.title || ' ' || coalesce((SELECT string_agg(t.title, ' ')
        FROM catalog_producttranslation t WHERE t.product_id = p.id AND t.status = 'PUBLISHED'), '')), 'A')
    || setweight(to_tsvector('simple', b.name || ' ' || coalesce((SELECT string_agg(t.name, ' ')
        FROM catalog_brandtranslation t WHERE t.brand_id = b.id AND t.status = 'PUBLISHED'), '')), 'B')
    || setweight(to_tsvector('simple', c.name || ' ' || coalesce((SELECT string_agg(t.name, ' ')
        FROM catalog_categorytranslation t WHERE t.category_id = c.id AND t.status = 'PUBLISHED'), '')), 'C')
    || setweight(to_tsvector('simple', p.description || ' ' || coalesce((SELECT string_agg(t.description, ' ')
        FROM catalog_producttranslation t WHERE t.product_id = p.id AND t.status = 'PUBLISHED'), '')), 'D')
FROM catalog_brand b, catalog_category c
WHERE b.id = p.brand_id AND c.id = p.category_id AND {where}
"""  # ADR-006/026: `simple` config over the source text and every PUBLISHED translation, so any language matches


def refresh_search(*, product_ids=None, brand: Brand | None = None, category: Category | None = None) -> None:
    """Rebuild `search_vector` for some products, or all of a brand's / a category's after a rename."""
    params: list[Any]
    if brand is not None:
        where, params = "p.brand_id = %s", [brand.pk]
    elif category is not None:
        where, params = "p.category_id = %s", [category.pk]
    else:
        where, params = "p.id = ANY(%s)", [list(product_ids or [])]
    with connection.cursor() as cursor:
        cursor.execute(_SEARCH_SQL.format(where=where), params)


# --- Products


def product_slug(brand_slug: str, title: str, public_id: str) -> str:
    """docs/04: `{brand-slug}-{title-slug}-{last6 of ULID}` (within 300 characters)."""
    suffix = public_id[-6:].lower()
    return f"{slugify(f'{brand_slug} {title}')[: 300 - len(suffix) - 1].rstrip('-')}-{suffix}"


@transaction.atomic
def save_product_details(
    *,
    product: Product,
    title: str,
    description: str,
    gender: str,
    season: str,
    category: Category,
    actor=None,
    request=None,
) -> Product:
    """Staff edits of the source text and taxonomy. The slug stays (links and SEO keep working)."""
    title = title.strip()
    if not title:
        raise _invalid("title")
    if gender not in Gender.values:
        raise _invalid("gender", "invalid_choice")
    before = {"title": product.title, "category": product.category.path, "gender": product.gender}
    product.title, product.description, product.gender = title, description.strip(), gender
    product.season, product.category = season.strip()[:20], category
    product.save()
    refresh_search(product_ids=[product.pk])
    request_translation("product", [product.public_id])
    after = {"title": title, "category": category.path, "gender": gender}
    _audit("product.edited", product, actor, before=before, after=after, request=request)
    return product


def transition_product(*, product: Product, to: str, actor=None, reason: str = "", request=None) -> Product:
    """docs/06 Product. Publishing stamps `published_at` and clears the unpublished reasons."""
    with transaction.atomic():
        PRODUCT_STATES.transition(product, to, actor=actor, reason=reason, request=request)
        if to == S.PUBLISHED:
            product.published_at, product.unpublished_reasons = timezone.now(), []
            product.save(update_fields=["published_at", "unpublished_reasons", "updated_at"])
    return product


def staff_transition_product(*, product: Product, to: str, actor, reason: str = "", request=None) -> Product:
    if to not in STAFF_TRANSITIONS.get(product.status, []):
        raise DomainError("INVALID_STATE_TRANSITION", details={"from": product.status, "to": to})
    return transition_product(product=product, to=to, actor=actor, reason=reason, request=request)


# --- Site settings (Super Admin, docs/04 §3)


@transaction.atomic
def save_site_settings(
    *,
    new_arrival_days: int,
    publish_min_quality: int,
    past_due_grace_days: int,
    renewal_reminder_days: int = 3,
    refund_approval_threshold_amount: Decimal,
    refund_approval_threshold_currency: str,
    actor,
    request=None,
) -> SiteSetting:
    currency = refund_approval_threshold_currency.strip().upper()
    if not 1 <= new_arrival_days <= 365:
        raise _invalid("new_arrival_days")
    if not 0 <= publish_min_quality <= 100:
        raise _invalid("publish_min_quality")
    if not 0 <= past_due_grace_days <= 30:
        raise _invalid("past_due_grace_days")
    if not 0 <= renewal_reminder_days <= 30:
        raise _invalid("renewal_reminder_days")
    if refund_approval_threshold_amount < 0:
        raise _invalid("refund_approval_threshold_amount", "must_be_positive")
    if currency not in l10n.currencies():
        raise _invalid("refund_approval_threshold_currency", "unknown_currency")
    row, _ = SiteSetting.objects.select_for_update().get_or_create(pk=1)
    fields = {
        "new_arrival_days": new_arrival_days,
        "publish_min_quality": publish_min_quality,
        "past_due_grace_days": past_due_grace_days,
        "renewal_reminder_days": renewal_reminder_days,
        "refund_approval_threshold_amount": str(refund_approval_threshold_amount),
        "refund_approval_threshold_currency": currency,
    }
    before = {name: str(getattr(row, name)) for name in fields}
    for name, value in fields.items():
        setattr(row, name, value)
    row.updated_by = actor
    row.save()
    record_audit(
        action="site_settings.updated",
        target_type="catalog.sitesetting",
        actor=actor,
        before=before,
        after={name: str(value) for name, value in fields.items()},
        request=request,
    )
    return row


BANNER_FIELDS = {"title": 80, "text": 160, "link": 300, "image_url": 500}
MAX_BANNERS = 3


def _safe_link(value: str, *, relative_ok: bool) -> bool:
    return (relative_ok and value.startswith("/") and not value.startswith("//")) or value.startswith("https://")


HOME_VIDEO_SLOTS = ("hero", "step_1", "step_2", "step_3")
HOME_VIDEO_MAX_BYTES = 30 * 1024 * 1024
HOME_VIDEO_TYPES = {"mp4": "video/mp4", "webm": "video/webm"}
HOME_COUNTS = {"brand_cards_count": (1, 24), "brand_rails_count": (1, 12), "brand_rail_products": (2, 12)}


def _video_kind(head: bytes) -> str:
    """mp4 (ISO base media: `ftyp` box at byte 4) or webm (EBML header); anything else is refused."""
    if head[4:8] == b"ftyp":
        return "mp4"
    return "webm" if head[:4] == b"\x1a\x45\xdf\xa3" else ""


def _store_home_video(upload) -> str:
    """A staff-uploaded home page video → its public-assets key (ADR-041). Checked by content, not by name."""
    if upload.size > HOME_VIDEO_MAX_BYTES:
        raise _invalid("video", "video_too_large")
    data = upload.read()
    kind = _video_kind(data[:16])
    if not kind:
        raise _invalid("video", "video_type")
    key = storage.object_key("public-assets", f"home-{new_public_id('vid')}", kind)
    try:
        storage.client().put_object(
            Bucket=storage.bucket_name("public-assets"),
            Key=key,
            Body=data,
            ContentType=HOME_VIDEO_TYPES[kind],
            CacheControl="public, max-age=31536000",
        )
    except Exception as exc:  # storage down or not configured: say so instead of a server error
        raise _invalid("video", "video_storage") from exc
    return key


def _drop_home_videos(keys: list[str]) -> None:
    for key in filter(None, keys):
        try:
            storage.client().delete_object(Bucket=storage.bucket_name("public-assets"), Key=key)
        except Exception:  # noqa: S112 - an orphaned public file is harmless; the setting is what matters
            continue


def save_homepage_config(
    *,
    show_categories: bool,
    show_featured_brands: bool,
    show_new_arrivals: bool,
    new_arrivals_count: int,
    hero_product: str,
    banners: list[dict],
    actor,
    request=None,
    show_how_it_works: bool | None = None,
    show_brand_rails: bool | None = None,
    brand_cards_count: int | None = None,
    brand_rails_count: int | None = None,
    brand_rail_products: int | None = None,
    videos: dict | None = None,
    remove_videos: tuple[str, ...] = (),
) -> SiteSetting:
    """Console → Home page (P4-T09, ADR-041). Links: site paths or https; images: https only. `videos`: slot
    (HOME_VIDEO_SLOTS) → uploaded mp4/webm; `remove_videos`: slots to clear. Settings left as None keep their
    current value. Audited."""
    if not 1 <= new_arrivals_count <= 48:
        raise _invalid("new_arrivals_count")
    current = selectors.homepage_config()
    sizes = {"brand_cards_count": brand_cards_count, "brand_rails_count": brand_rails_count,
             "brand_rail_products": brand_rail_products}  # fmt: skip
    for name, value in sizes.items():
        low, high = HOME_COUNTS[name]
        if value is None:
            sizes[name] = current[name]
        elif not low <= value <= high:
            raise _invalid(name)
    videos = {slot: upload for slot, upload in (videos or {}).items() if upload}
    if any(slot not in HOME_VIDEO_SLOTS for slot in [*videos, *remove_videos]):
        raise _invalid("video", "invalid_choice")
    hero_product = hero_product.strip()
    if hero_product and not Product.objects.filter(slug=hero_product, status=ProductStatus.PUBLISHED).exists():
        raise _invalid("hero_product", "unknown_product")
    cleaned = []
    for banner in banners:
        banner = {key: (banner.get(key) or "").strip() for key in BANNER_FIELDS}
        if not any(banner.values()):
            continue
        if not banner["title"] or any(len(banner[key]) > size for key, size in BANNER_FIELDS.items()):
            raise _invalid("banners", "banner_invalid")
        if banner["link"] and not _safe_link(banner["link"], relative_ok=True):
            raise _invalid("banners", "banner_link")
        if banner["image_url"] and not _safe_link(banner["image_url"], relative_ok=False):
            raise _invalid("banners", "banner_image")
        cleaned.append(banner)
    if len(cleaned) > MAX_BANNERS:
        raise _invalid("banners", "banner_invalid")
    step_keys = (current["step_video_keys"] + ["", "", ""])[:3]
    keys = {"hero": current["hero_video_key"], **{f"step_{n}": key for n, key in enumerate(step_keys, 1)}}
    stored = {slot: _store_home_video(upload) for slot, upload in videos.items()}  # all checked before any change
    replaced = [keys[slot] for slot in {*stored, *remove_videos}]
    for slot in remove_videos:
        keys[slot] = ""
    keys |= stored
    config = {
        "show_categories": show_categories,
        "show_featured_brands": show_featured_brands,
        "show_new_arrivals": show_new_arrivals,
        "new_arrivals_count": new_arrivals_count,
        "hero_product": hero_product,
        "banners": cleaned,
        "show_how_it_works": current["show_how_it_works"] if show_how_it_works is None else show_how_it_works,
        "show_brand_rails": current["show_brand_rails"] if show_brand_rails is None else show_brand_rails,
        **sizes,
        "hero_video_key": keys["hero"],
        "step_video_keys": [keys["step_1"], keys["step_2"], keys["step_3"]],
    }
    row, _ = SiteSetting.objects.select_for_update().get_or_create(pk=1)
    before = row.homepage_config
    row.homepage_config = config
    row.updated_by = actor
    row.save()
    transaction.on_commit(lambda: _drop_home_videos(replaced))
    record_audit(
        action="homepage.updated",
        target_type="catalog.sitesetting",
        actor=actor,
        before=before,
        after=config,
        request=request,
    )
    return row


def set_tryon_mode(*, product: Product, mode: str, actor=None, request=None) -> None:
    """Asset publish/rollback (P6-T12) decides how a product can be tried on."""
    if mode not in TryOnMode.values:
        raise _invalid("tryon_mode", "invalid_choice")
    before = Product.objects.filter(pk=product.pk).values_list("tryon_mode", flat=True).first()
    product.tryon_mode = mode
    if before == mode:  # compared with the stored value: callers may hold a stale instance
        return
    Product.objects.filter(pk=product.pk).update(tryon_mode=mode, updated_at=timezone.now())
    _audit("product.tryon_mode", product, actor, before={"tryon_mode": before}, after={"tryon_mode": mode},
           request=request)  # fmt: skip


# --- Imports (docs/07 F5): the only way source data enters the catalog


@dataclass(frozen=True)
class UpsertResult:
    product: Product
    variant: Variant
    created: bool  # a new variant (and maybe a new product)
    price_spike: dict | None = None  # {offer, old, new, percent} when the change beat the source's threshold


@transaction.atomic
def upsert_from_normalized(
    *, source, item: NormalizedProduct, product: Product | None = None, text_changed: bool = True, media_allowed: bool
) -> UpsertResult:
    """Create or update the product, variant, offer, images and dimensions for one source variant.

    `product` is the product another variant of the same source product already belongs to (ingestion knows).
    Product text is rewritten only when the source changed it (`text_changed`), so staff edits survive re-imports.
    New products start IMPORTED; quality scoring and publishing are P3-T08.
    """
    category = Category.objects.get(path=item.category_path)
    now = timezone.now()
    variant = (
        Variant.objects.select_related("product").select_for_update()
        .filter(source=source, source_variant_id=item.source_variant_id).first()
    )  # fmt: skip
    created = variant is None
    product = variant.product if variant else product
    if product is None:
        public_id = new_public_id(Product.PUBLIC_ID_PREFIX)
        product = Product.objects.create(
            public_id=public_id,
            slug=product_slug(source.brand.slug, item.title, public_id),
            brand=source.brand,
            category=category,
            title=item.title,
            description=item.description,
            gender=item.gender,
            first_seen_at=now,
        )
    elif text_changed:
        product.title, product.description, product.category, product.gender = (
            item.title, item.description, category, item.gender,
        )  # fmt: skip
        product.save(update_fields=["title", "description", "category", "gender", "updated_at"])
    variant = variant or Variant(product=product, source=source, source_variant_id=item.source_variant_id)
    variant.sku, variant.gtin, variant.color_name = item.sku, item.gtin, item.color_name
    variant.color_family, variant.size_label, variant.is_active = item.color_family, item.size_label, True
    variant.save()
    previous = Offer.objects.filter(variant=variant, source=source).values("amount", "currency", "held").first()
    spike = _price_spike(previous, item, source.price_change_alert_percent)
    held = bool(spike) or bool(previous and previous["held"])
    offer, _ = Offer.objects.update_or_create(
        variant=variant,
        source=source,
        defaults={
            "amount": item.amount,
            "currency": item.currency,
            "compare_at_amount": item.compare_at_amount,
            "in_stock": item.in_stock,
            "product_url": item.product_url,
            "affiliate_url": item.affiliate_url,
            "checked_at": now,
            "is_stale": held,
            "held": held,
            "ship_countries": item.ship_countries,
        },
    )
    _upsert_media(product, variant, item.image_urls, media_allowed)
    for key, value in item.dimensions.items():
        existing = ProductDimension.objects.filter(product=product, key=key).first()
        if existing is None:
            ProductDimension.objects.create(product=product, key=key, value_mm=value, source=DimensionSource.SOURCE)
        elif existing.source == DimensionSource.SOURCE and existing.value_mm != value:  # staff/partner values win
            existing.value_mm = value
            existing.save(update_fields=["value_mm", "updated_at"])
    if created or text_changed:
        refresh_search(product_ids=[product.pk])
        request_translation("product", [product.public_id])  # F11: only when the source text changed
    return UpsertResult(
        product=product, variant=variant, created=created, price_spike=spike and {**spike, "offer": offer}
    )


def _price_spike(previous: Any, item: NormalizedProduct, threshold) -> dict | None:
    """ADR-028: a change of more than the source's `price_change_alert_percent` (same currency) is held."""
    if not previous or previous["currency"] != item.currency or not previous["amount"] or not threshold:
        return None
    percent = abs(item.amount - previous["amount"]) / previous["amount"] * 100
    if percent <= threshold:
        return None
    return {"old": str(previous["amount"]), "new": str(item.amount), "percent": round(float(percent), 1)}


def release_offer(*, offer: Offer) -> None:
    """Staff acknowledged a PRICE_SPIKE: the offer is shown again with its new price."""
    Offer.objects.filter(pk=offer.pk).update(held=False, is_stale=False, checked_at=timezone.now())
    evaluate_product(product=offer.variant.product)


def _upsert_media(product: Product, variant: Variant, urls: list[str], media_allowed: bool) -> None:
    """One row per image URL; `sha256` is of the URL until the media task downloads the file (P3-T09)."""
    rights = RightsStatus.APPROVED if media_allowed else RightsStatus.RESTRICTED
    for order, url in enumerate(urls):
        digest = hashlib.sha256(url.encode()).hexdigest()
        primary = order == 0 and product.primary_media_id is None
        defaults = {"variant": variant, "sha256": digest, "sort_order": order, "rights_status": rights}
        defaults["role"] = MediaRole.PRIMARY if primary else MediaRole.GALLERY
        media, _ = ProductMedia.objects.get_or_create(product=product, source_url=url, defaults=defaults)
        if media.role == MediaRole.PRIMARY and product.primary_media_id is None:
            product.primary_media = media
            product.save(update_fields=["primary_media", "updated_at"])


@transaction.atomic
def record_media_file(
    *,
    media: ProductMedia,
    sha256: str,
    width: int,
    height: int,
    image_class: str,
    object_key: str = "",
    view: str = "",
) -> bool:
    """What the media task found for one image. → False when the file repeats another image of the same
    product: that row is dropped (docs/04 ProductMedia `sha256` dedupe). A staff image class stays."""
    if ProductMedia.objects.filter(product_id=media.product_id, sha256=sha256).exclude(pk=media.pk).exists():
        drop_media(media=media)
        return False
    media.sha256, media.width, media.height = sha256, width, height
    media.object_key = object_key or media.object_key
    if not media.image_class_manual:
        media.image_class = image_class
    if view and not media.view_manual:
        media.view = view
    media.save(update_fields=["sha256", "width", "height", "object_key", "image_class", "view", "updated_at"])
    return True


@transaction.atomic
def drop_media(*, media: ProductMedia) -> None:
    """An image gone at the source, or a duplicate. The next image takes over as primary."""
    product = Product.objects.select_for_update().get(pk=media.product_id)
    was_primary = product.primary_media_id == media.pk
    media.delete()
    if was_primary:
        successor = product.media.order_by("sort_order", "id").first()
        if successor is not None:
            successor.role = MediaRole.PRIMARY
            successor.save(update_fields=["role", "updated_at"])
        product.primary_media = successor
        product.save(update_fields=["primary_media", "updated_at"])


def set_image_class(*, media: ProductMedia, image_class: str, actor, request=None) -> ProductMedia:
    """Staff override of the classifier (P3-T09); later checks keep it."""
    if image_class not in ImageClass.values:
        raise _invalid("image_class")
    before = {"image_class": media.image_class, "manual": media.image_class_manual}
    media.image_class, media.image_class_manual = image_class, True
    media.save(update_fields=["image_class", "image_class_manual", "updated_at"])
    _audit("media.image_class_set", media, actor, before=before, after={"image_class": image_class},
           request=request)  # fmt: skip
    return media


def set_media_view(*, media: ProductMedia, view: str, actor, request=None) -> ProductMedia:
    """Staff override of the front/back detector (ADR-040); later checks keep it."""
    if view not in MediaView.values:
        raise _invalid("view")
    before = {"view": media.view, "manual": media.view_manual}
    media.view, media.view_manual = view, True
    media.save(update_fields=["view", "view_manual", "updated_at"])
    _audit("media.view_set", media, actor, before=before, after={"view": view}, request=request)
    return media


# --- Archiving many products at once (brand issue, takedown F10)


def archive_products(*, products, actor=None, reason: str, taken_down: bool = False) -> int:
    """Archive every product of `products` that is not archived yet, each through the docs/06 machine
    (IMPORTED/VALIDATED pass through REVIEW). → how many were archived.
    ponytail: one transaction per product in the caller's process; move to a task if brands reach 10k products."""
    count = 0
    for product in products.exclude(status=S.ARCHIVED).order_by("id"):
        with transaction.atomic():
            if product.status in (S.IMPORTED, S.VALIDATED):
                transition_product(product=product, to=S.REVIEW, actor=actor, reason=reason)
            transition_product(product=product, to=S.ARCHIVED, actor=actor, reason=reason)
            if taken_down:
                product.unpublished_reasons = sorted({*product.unpublished_reasons, UnpublishedReason.TAKEN_DOWN})
                product.save(update_fields=["unpublished_reasons", "updated_at"])
        count += 1
    return count


def revoke_media(*, products) -> int:
    """Takedown: the images may no longer be shown, and our stored copies are deleted. → copies deleted."""
    media = ProductMedia.objects.filter(product__in=products)
    keys = list(media.exclude(object_key="").values_list("object_key", flat=True))
    for key in keys:  # ponytail: no CDN purge yet (no CDN API wired); cached copies expire with their TTL
        storage.client().delete_object(Bucket=storage.bucket_name("public-assets"), Key=key)
    media.update(rights_status=RightsStatus.REVOKED, object_key="")
    return len(keys)


@transaction.atomic
def take_down_brand(*, brand: Brand, reason: str, evidence: str, actor, request=None) -> Brand:
    """F10 for a whole brand: TAKEN_DOWN hides it and every product at once; only the takedown flow sets it."""
    before = {"status": brand.status}
    brand.status = BrandStatus.TAKEN_DOWN
    brand.is_featured, brand.featured_rank = False, None
    brand.save(update_fields=["status", "is_featured", "featured_rank", "updated_at"])
    _audit("brand.taken_down", brand, actor, before=before,
           after={"status": brand.status, "reason": reason, "evidence": evidence}, request=request)  # fmt: skip
    return brand


# --- Last-good rollback (ADR-028)


def restore_source_state(*, source, state: dict) -> dict[str, int]:
    """Put a source's products and offers back as `state` recorded them. A restore, not a staff decision: statuses
    are set directly (the caller audits it). Products and offers that appeared after the snapshot are hidden —
    products to REVIEW, offers stale — for staff to look at. → counts."""
    products = selectors.source_products(source=source)
    counts = {"products": 0, "offers": 0, "hidden_products": 0, "hidden_offers": 0}
    for status in set(state["products"].values()):
        ids = [public_id for public_id, value in state["products"].items() if value == status]
        changed = products.filter(public_id__in=ids).exclude(status=status)
        extra = {"published_at": timezone.now()} if status == S.PUBLISHED else {}
        counts["products"] += changed.update(status=status, **extra)
    counts["hidden_products"] = (
        products.exclude(public_id__in=list(state["products"])).exclude(status__in=(S.ARCHIVED, S.REVIEW))
        .update(status=S.REVIEW)
    )  # fmt: skip
    offers = Offer.objects.filter(source=source)
    for public_id, values in state["offers"].items():
        counts["offers"] += offers.filter(public_id=public_id).update(
            amount=Decimal(values["amount"]), currency=values["currency"], in_stock=values["in_stock"],
            is_stale=values["is_stale"], held=False,  # the last good price is back: nothing left to hold
        )  # fmt: skip
    counts["hidden_offers"] = offers.exclude(public_id__in=list(state["offers"])).update(is_stale=True)
    return counts


# --- Duplicates (ADR-028): found by import and nightly, merged or dismissed by staff only

SIMILAR_TITLE = 0.8  # trigram similarity of titles, within a brand, together with the same primary image


def find_duplicates(*, product: Product) -> int:
    """Open DuplicateCandidates for `product`: same GTIN, same SKU within the brand, or the same primary image file
    with a near-identical title within the brand. The older product is the primary. A dismissed pair stays
    dismissed. → candidates created."""
    if product.merged_into_id:
        return 0
    others = Product.objects.exclude(pk=product.pk).filter(merged_into=None)
    variants = list(product.variants.values_list("gtin", "sku"))
    found: dict[int, tuple[str, int]] = {}
    gtins = [gtin for gtin, _ in variants if gtin]
    for pk in others.filter(variants__gtin__in=gtins).values_list("pk", flat=True).distinct() if gtins else []:
        found.setdefault(pk, (DuplicateReason.SAME_GTIN, 100))
    skus = [sku for _, sku in variants if sku]
    if skus:
        same_sku = others.filter(brand_id=product.brand_id, variants__sku__in=skus).values_list("pk", flat=True)
        for pk in same_sku.distinct():
            found.setdefault(pk, (DuplicateReason.SAME_SKU, 90))
    image = ProductMedia.objects.filter(pk=product.primary_media_id or 0).exclude(width=0).first()
    if image is not None:
        similar = (
            others.filter(brand_id=product.brand_id, primary_media__sha256=image.sha256)
            .annotate(similarity=TrigramSimilarity("title", product.title))
            .filter(similarity__gte=SIMILAR_TITLE)
        )
        for row in similar:
            found.setdefault(row.pk, (DuplicateReason.SIMILAR_TITLE_IMAGE, round(row.similarity * 100)))
    created = 0
    for other_pk, (reason, score) in found.items():
        primary, duplicate = sorted((product.pk, other_pk))
        if DuplicateCandidate.objects.filter(
            Q(primary_product_id=primary, duplicate_product_id=duplicate)
            | Q(primary_product_id=duplicate, duplicate_product_id=primary)
        ).exists():
            continue
        DuplicateCandidate.objects.create(
            primary_product_id=primary, duplicate_product_id=duplicate, reason=reason, score=score
        )
        created += 1
    return created


def find_all_duplicates() -> int:
    """Nightly task (ADR-028): every live product, so pairs across sources and older imports are found too."""
    return sum(find_duplicates(product=product) for product in Product.objects.filter(merged_into=None).iterator())


# ADR-028 merge: apps that point at products (favorites, looks …) register a move in AppConfig.ready(), so catalog
# never imports them. Called as move(dropped, kept) inside the merge transaction.
_PRODUCT_MERGES: dict = {}


def register_product_merge(name: str, move) -> None:
    _PRODUCT_MERGES[name] = move


@transaction.atomic
def merge_duplicate(*, candidate: DuplicateCandidate, actor, keep_duplicate: bool = False, request=None) -> Product:
    """Move variants (with their offers), images, dimensions and translations to the kept product; the other one
    is ARCHIVED with `merged_into`, so its old slug can redirect. `keep_duplicate` keeps the newer one instead."""
    if candidate.status != DuplicateStatus.OPEN:
        raise DomainError("INVALID_STATE_TRANSITION", details={"from": candidate.status, "to": "MERGED"})
    keep, drop = candidate.primary_product, candidate.duplicate_product
    if keep_duplicate:
        keep, drop = drop, keep
    keep = Product.objects.select_for_update().get(pk=keep.pk)
    drop = Product.objects.select_for_update().get(pk=drop.pk)
    drop.variants.update(product=keep)
    kept_files = set(keep.media.values_list("sha256", flat=True))
    drop.media.filter(sha256__in=kept_files).delete()
    drop.media.update(product=keep)
    kept_keys = set(keep.dimensions.values_list("key", flat=True))
    drop.dimensions.exclude(key__in=kept_keys).update(product=keep)
    kept_languages = set(keep.translations.values_list("language_id", flat=True))
    drop.translations.exclude(language_id__in=kept_languages).update(product=keep)
    for _name, move in sorted(_PRODUCT_MERGES.items()):
        move(drop, keep)
    archive_products(products=Product.objects.filter(pk=drop.pk), actor=actor, reason="merged")
    Product.objects.filter(pk=drop.pk).update(merged_into=keep, primary_media=None)
    candidate.status, candidate.reviewed_by, candidate.reviewed_at = DuplicateStatus.MERGED, actor, timezone.now()
    candidate.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"])
    DuplicateCandidate.objects.filter(status=DuplicateStatus.OPEN).filter(
        Q(primary_product=drop) | Q(duplicate_product=drop)
    ).update(status=DuplicateStatus.DISMISSED, reviewed_by=actor, reviewed_at=timezone.now())
    refresh_search(product_ids=[keep.pk])
    _audit("product.merged", keep, actor, before={"merged": drop.public_id}, after={"kept": keep.public_id},
           request=request)  # fmt: skip
    return keep


def dismiss_duplicate(*, candidate: DuplicateCandidate, actor, request=None) -> DuplicateCandidate:
    if candidate.status != DuplicateStatus.OPEN:
        raise DomainError("INVALID_STATE_TRANSITION", details={"from": candidate.status, "to": "DISMISSED"})
    candidate.status, candidate.reviewed_by, candidate.reviewed_at = DuplicateStatus.DISMISSED, actor, timezone.now()
    candidate.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"])
    _audit("product.duplicate_dismissed", candidate.primary_product, actor,
           after={"other": candidate.duplicate_product.public_id}, request=request)  # fmt: skip
    return candidate


def confirm_offer(*, source, source_variant_id: str) -> Product | None:
    """The source still lists the variant with unchanged data: the offer is fresh again (docs/04 Offer.checked_at).
    → its product when that product was STALE and needs re-evaluating."""
    offers = Offer.objects.filter(source=source, variant__source_variant_id=source_variant_id)
    was_stale = (
        offers.filter(is_stale=True, variant__product__status=S.STALE).select_related("variant__product").first()
    )
    offers.update(checked_at=timezone.now())
    offers.filter(held=False).update(is_stale=False)  # a held price spike stays hidden until acknowledged
    return was_stale.variant.product if was_stale else None


# --- Automatic product states (docs/06 Product, P3-T08)

STALE_ARCHIVE_AFTER = timedelta(days=14)
BLOCKING = {UnpublishedReason.NO_PRICE, UnpublishedReason.NO_TAXONOMY, UnpublishedReason.NO_PERMISSION}


def evaluate_product(*, product: Product, policy_ok: bool = True) -> Product:
    """Score the product and take the automatic steps of docs/06. Staff decisions (REVIEW, ARCHIVED) stay."""
    product = (
        Product.objects.select_related("brand", "category")
        .prefetch_related("variants__offers", "media").get(pk=product.pk)
    )  # fmt: skip
    threshold = SiteSetting.objects.get_or_create(pk=1)[0].publish_min_quality
    points, reasons = quality.score(product, threshold=threshold, policy_ok=policy_ok)
    if (product.quality_score, product.unpublished_reasons) != (points, reasons):
        product.quality_score, product.unpublished_reasons = points, reasons
        product.save(update_fields=["quality_score", "unpublished_reasons", "updated_at"])
    if product.status == S.IMPORTED:
        transition_product(product=product, to=S.REVIEW if BLOCKING & set(reasons) else S.VALIDATED,
                           reason=",".join(reasons))  # fmt: skip
    # Images not downloaded yet have no size: a score held back only by that waits for the media step (P3-T09)
    # instead of sending the product to staff review.
    media_pending = any(m.width == 0 and m.rights_status == RightsStatus.APPROVED for m in product.media.all())
    if product.status == S.VALIDATED and media_pending and not BLOCKING & set(reasons):
        return product
    if product.status == S.VALIDATED:
        if reasons:
            transition_product(product=product, to=S.REVIEW, reason=",".join(reasons))
        elif product.brand.status == BrandStatus.ACTIVE:  # else it waits, validated, for the brand
            transition_product(product=product, to=S.PUBLISHED, reason="quality")
    elif product.status == S.STALE and UnpublishedReason.NO_PRICE not in reasons:
        transition_product(product=product, to=S.PUBLISHED, reason="fresh offer")
    return product


def mark_stale_offers(*, now=None) -> dict[str, int]:
    """Offers not confirmed within their source's `stale_after_hours` go stale; a published product whose offers
    are all stale becomes STALE, and one STALE for 14 days is ARCHIVED (docs/04 Offer, docs/06)."""
    now = now or timezone.now()
    offers = (
        Offer.objects.filter(is_stale=False)
        .annotate(
            stale_at=ExpressionWrapper(
                F("checked_at") + F("source__stale_after_hours") * timedelta(hours=1), output_field=DateTimeField()
            )  # fmt: skip
        )
        .filter(stale_at__lt=now)
    )
    stale_offers = offers.update(is_stale=True)
    fresh = Offer.objects.filter(variant__product=OuterRef("pk"), is_stale=False)
    hidden = archived = 0
    for product in Product.objects.filter(status=S.PUBLISHED).exclude(Exists(fresh)):
        product.unpublished_reasons = sorted(set(product.unpublished_reasons) | {UnpublishedReason.NO_PRICE})
        product.save(update_fields=["unpublished_reasons", "updated_at"])
        transition_product(product=product, to=S.STALE, reason="all offers stale")
        hidden += 1
    for product in Product.objects.filter(status=S.STALE, updated_at__lt=now - STALE_ARCHIVE_AFTER):
        transition_product(product=product, to=S.ARCHIVED, reason="stale for 14 days")
        archived += 1
    return {"offers": stale_offers, "hidden": hidden, "archived": archived}


@transaction.atomic
def repoint_variants(*, moves: list[tuple[int, str]], source, target) -> int:
    """P11-T05: variant pk → its id at the new source. Product and variant public ids never change; each variant's
    offer moves with it. → variants moved."""
    for variant_pk, new_id in moves:
        Variant.objects.filter(pk=variant_pk, source=source).update(source=target, source_variant_id=new_id)
        Offer.objects.filter(variant_id=variant_pk, source=source).update(source=target)
    return len(moves)
