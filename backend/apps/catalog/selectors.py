"""Read side of the catalog. Public selectors (only PUBLISHED products of ACTIVE brands) arrive with P3-T10."""

from django.db.models import Count, Q

from .enums import RightsStatus
from .models import Brand, Category, Offer, Product, ProductMedia, SiteSetting, Variant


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
