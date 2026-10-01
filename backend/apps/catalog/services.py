"""Write side of the catalog. Every staff change is audited; product status moves only through PRODUCT_STATES."""

from decimal import Decimal

from django.db import transaction
from django.db.models import Value
from django.db.models.functions import Concat, Substr
from django.utils import timezone
from django.utils.text import slugify

from apps.core.exceptions import DomainError
from apps.core.services import record_audit
from apps.core.state import StateMachine
from apps.localization import selectors as l10n

from .enums import BrandStatus, BrandTier, CategoryKind, GarmentType, Gender, ProductStatus, TryOnMode
from .models import Brand, Category, Product, SiteSetting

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
    brand.name, brand.slug, brand.country, brand.tier = name, slug, country, tier
    brand.status = brand.status if taken_down else status
    brand.is_featured, brand.featured_rank = is_featured, featured_rank if is_featured else None
    brand.description = description.strip()
    brand.save()
    after = {"name": name, "slug": slug, "status": brand.status, "tier": tier}
    _audit("brand.saved", brand, actor, before=before, after=after, request=request)
    return brand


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
    category.save()
    if old_path and old_path != path:
        Category.objects.filter(path__startswith=old_path + "/").update(
            path=Concat(Value(path), Substr("path", len(old_path) + 1))
        )
    _audit("category.saved", category, actor, before={"path": old_path}, after={"path": path}, request=request)
    return category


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
    if refund_approval_threshold_amount < 0:
        raise _invalid("refund_approval_threshold_amount", "must_be_positive")
    if currency not in l10n.currencies():
        raise _invalid("refund_approval_threshold_currency", "unknown_currency")
    row, _ = SiteSetting.objects.select_for_update().get_or_create(pk=1)
    fields = {
        "new_arrival_days": new_arrival_days,
        "publish_min_quality": publish_min_quality,
        "past_due_grace_days": past_due_grace_days,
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
