"""Favorites, saved looks, style profile and the recommendation settings (docs/04 §10, docs/05 §2.10).

Limits come from the subject's plan (FAVORITES_MAX, SAVED_LOOKS_MAX); every product must be public and available
in the viewer's country (ADR-027).
"""

from decimal import Decimal, InvalidOperation

import waffle
from django.db import IntegrityError, transaction
from waffle.models import Switch

from apps.catalog import selectors as catalog
from apps.catalog.enums import ColorFamily
from apps.core.enums import SubjectType
from apps.core.exceptions import DomainError
from apps.core.services import record_audit
from apps.core.subjects import Subject
from apps.subscriptions.features import FAVORITES_MAX, SAVED_LOOKS_MAX
from apps.subscriptions.services import entitlements

from .enums import SIZE_KEYS, Occasion
from .models import Favorite, RecommendationSettings, SavedLook, SavedLookItem, StyleProfile

SWITCH = "recommendations_enabled"  # docs/13 §8


def _invalid(field: str, code: str = "invalid") -> DomainError:
    return DomainError("VALIDATION_ERROR", fields={field: [code]})


def _audit(action: str, target, actor, *, before=None, after=None, request=None) -> None:
    record_audit(action=action, target_type=target._meta.label_lower,
                 target_public_id=getattr(target, "public_id", str(target.pk)), actor=actor, before=before,
                 after=after, request=request)  # fmt: skip


def _owned(subject: Subject):
    return {"subject_type": subject.type, "subject_id": subject.id}


def _check_limit(subject: Subject, feature: str, current: int) -> None:
    """COUNT features used as a ceiling on stored rows (not consumed usage)."""
    decision = entitlements.decide(subject=subject, feature=feature)
    if decision.unlimited:
        return
    limit = decision.limit or 0
    if current < limit:
        return
    guest = subject.type == SubjectType.GUEST
    code = "GUEST_LIMIT_SIGNUP_REQUIRED" if guest else ("QUOTA_EXCEEDED" if limit else "ENTITLEMENT_DENIED")
    raise DomainError(code, details={"feature": feature, "limit": limit})


def _product(product_id: str, country: str | None, field: str = "product"):
    product = catalog.public_products(country).filter(public_id=product_id).first()
    if product is None:
        raise _invalid(field, "not_found")
    return product


def _variant(product, variant_id: str, field: str = "variant"):
    if not variant_id:
        return None
    variant = next((v for v in product.variants.all() if v.public_id == variant_id), None)
    if variant is None:
        raise _invalid(field, "not_found")
    return variant


# --- Settings (console)


def settings_row() -> RecommendationSettings:
    return RecommendationSettings.objects.get_or_create(pk=1)[0]


WEIGHTS = ("weight_preference", "weight_size", "weight_budget", "weight_compatibility", "weight_freshness",
           "weight_quality", "weight_popularity", "reason_min_signal")  # fmt: skip
INT_LIMITS = {
    "rail_size": (1, 48),
    "candidate_pool": (20, 2000),
    "popularity_days": (1, 365),
    "look_max_items": (2, 24),
}


def save_settings(*, data: dict, enabled: bool, actor, request=None) -> RecommendationSettings:
    row = settings_row()
    fields = [*WEIGHTS, *INT_LIMITS, "neutral_colors"]
    before = {name: str(getattr(row, name)) for name in fields} | {"enabled": waffle.switch_is_active(SWITCH)}
    for name in WEIGHTS:
        try:
            number = Decimal(str(data[name]))
        except (InvalidOperation, KeyError):
            raise _invalid(name) from None
        if not Decimal("0") <= number <= Decimal("1"):
            raise _invalid(name, "out_of_range")
        setattr(row, name, number)
    for name, (low, high) in INT_LIMITS.items():
        try:
            value = int(data[name])
        except (TypeError, ValueError, KeyError):
            raise _invalid(name) from None
        if not low <= value <= high:
            raise _invalid(name, "out_of_range")
        setattr(row, name, value)
    colors = list(dict.fromkeys(data.get("neutral_colors") or []))
    if any(color not in ColorFamily.values for color in colors):
        raise _invalid("neutral_colors")
    row.neutral_colors = colors
    row.updated_by = actor
    row.save()
    Switch.objects.update_or_create(name=SWITCH, defaults={"active": enabled})
    _audit("engagement.recommendation_settings", row, actor, before=before,
           after={name: str(getattr(row, name)) for name in fields} | {"enabled": enabled},
           request=request)  # fmt: skip
    return row


# --- Guest → user merge and product merges


def transfer_subject_rows(source: Subject, target: Subject) -> int:
    """docs/04 §10: one UPDATE per table; a favorite the user already has is kept, the guest's copy dropped."""
    mine = Favorite.objects.filter(**_owned(target)).values_list("product_id", "variant_id")
    theirs = Favorite.objects.filter(**_owned(source))
    for product_id, variant_id in mine:
        theirs.filter(product_id=product_id, variant_id=variant_id).delete()
    moved = theirs.update(subject_type=target.type, subject_id=target.id)
    return moved + SavedLook.objects.filter(**_owned(source), is_editorial=False).update(
        subject_type=target.type, subject_id=target.id
    )


def move_product(dropped, kept) -> None:
    """ADR-028 merge: favorites and look items follow the kept product; a favorite already on it wins."""
    for row in Favorite.objects.filter(product=dropped):
        duplicate = Favorite.objects.filter(subject_type=row.subject_type, subject_id=row.subject_id, product=kept,
                                            variant=row.variant).exists()  # fmt: skip
        if duplicate:
            row.delete()
        else:
            Favorite.objects.filter(pk=row.pk).update(product=kept)
    SavedLookItem.objects.filter(product=dropped).update(product=kept)


# --- Favorites


def add_favorite(*, subject: Subject, product_id: str, variant_id: str = "", country: str | None) -> Favorite:
    """Idempotent: saving the same product (and variant) again returns the stored row."""
    product = _product(product_id, country)
    variant = _variant(product, variant_id)
    existing = Favorite.objects.filter(**_owned(subject), product=product, variant=variant).first()
    if existing is not None:
        return existing
    with transaction.atomic():
        _check_limit(subject, FAVORITES_MAX, Favorite.objects.filter(**_owned(subject)).count())
        try:
            with transaction.atomic():
                return Favorite.objects.create(**_owned(subject), product=product, variant=variant)
        except IntegrityError:  # a parallel request saved it first
            return Favorite.objects.get(**_owned(subject), product=product, variant=variant)


def remove_favorite(*, subject: Subject, product_id: str) -> int:
    return Favorite.objects.filter(**_owned(subject), product__public_id=product_id).delete()[0]


# --- Looks


def _items(items: list[dict], country: str | None) -> list[tuple]:
    limit = settings_row().look_max_items
    if not items:
        raise _invalid("items", "empty")
    if len(items) > limit:
        raise _invalid("items", "too_many")
    rows, seen = [], set()
    for index, item in enumerate(items):
        product = _product(item.get("product", ""), country, f"items.{index}.product")
        variant = _variant(product, item.get("variant") or "", f"items.{index}.variant")
        if (product.pk, getattr(variant, "pk", None)) in seen:
            raise _invalid(f"items.{index}.product", "duplicate")
        seen.add((product.pk, getattr(variant, "pk", None)))
        rows.append((product, variant))
    return rows


def _title(title: str) -> str:
    title = (title or "").strip()
    if not title or len(title) > 80:
        raise _invalid("title")
    return title


def _put_items(look: SavedLook, rows: list[tuple]) -> None:
    look.items.all().delete()
    SavedLookItem.objects.bulk_create(
        SavedLookItem(look=look, product=product, variant=variant, position=index)
        for index, (product, variant) in enumerate(rows)
    )


@transaction.atomic
def create_look(*, subject: Subject, title: str, items: list[dict], country: str | None) -> SavedLook:
    title, rows = _title(title), _items(items, country)
    _check_limit(subject, SAVED_LOOKS_MAX, SavedLook.objects.filter(**_owned(subject), is_editorial=False).count())
    look = SavedLook.objects.create(**_owned(subject), title=title)
    _put_items(look, rows)
    return look


def own_look(subject: Subject, look_id: str) -> SavedLook:
    look = SavedLook.objects.filter(**_owned(subject), public_id=look_id, is_editorial=False).first()
    if look is None:
        raise DomainError("NOT_FOUND")  # someone else's look: never reveal it exists
    return look


@transaction.atomic
def update_look(*, subject: Subject, look_id: str, title: str | None = None, items: list[dict] | None = None,
                country: str | None) -> SavedLook:  # fmt: skip
    look = own_look(subject, look_id)
    if title is not None:
        look.title = _title(title)
        look.save(update_fields=["title", "updated_at"])
    if items is not None:
        _put_items(look, _items(items, country))
    return look


def add_to_look(*, subject: Subject, look_id: str, product_id: str, variant_id: str = "",
                country: str | None) -> SavedLook:  # fmt: skip
    """Website "Add to look": appends one product (no-op when it is already in the look)."""
    look = own_look(subject, look_id)
    items = [{"product": i.product.public_id, "variant": i.variant.public_id if i.variant else ""}
             for i in look.items.select_related("product", "variant")]  # fmt: skip
    if not any(i["product"] == product_id and i["variant"] == variant_id for i in items):
        items.append({"product": product_id, "variant": variant_id})
    return update_look(subject=subject, look_id=look_id, items=items, country=country)


def delete_look(*, subject: Subject, look_id: str) -> None:
    own_look(subject, look_id).delete()


# --- Editorial looks (console, P10-T04)


@transaction.atomic
def save_editorial_look(*, look: SavedLook | None, title: str, product_ids: list[str], actor,
                        request=None) -> SavedLook:  # fmt: skip
    """Staff-curated look. Products are checked as published, not per viewer country (they are shown filtered)."""
    rows = _items([{"product": pid} for pid in product_ids if pid], None)
    if look is None:
        look = SavedLook.objects.create(subject_type=SubjectType.USER, subject_id=actor.pk, title=_title(title),
                                        is_editorial=True)  # fmt: skip
    else:
        look.title = _title(title)
        look.save(update_fields=["title", "updated_at"])
    _put_items(look, rows)
    _audit("engagement.editorial_look_saved", look, actor, after={"title": look.title, "products": product_ids},
           request=request)  # fmt: skip
    return look


def delete_editorial_look(*, look: SavedLook, actor, request=None) -> None:
    _audit("engagement.editorial_look_deleted", look, actor, before={"title": look.title}, request=request)
    look.delete()


# --- Style profile (users only)


def style_profile(user_id: int) -> StyleProfile:
    return StyleProfile.objects.get_or_create(user_id=user_id)[0]


def _money(field: str, value) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise _invalid(field) from None
    if number < 0 or number >= Decimal("1e10"):
        raise _invalid(field, "out_of_range")
    return number


def save_style_profile(*, user_id: int, data: dict, currencies: list[str]) -> StyleProfile:
    """PUT /me/style-profile: every field is replaced. `currencies` = the enabled currency codes."""
    profile = style_profile(user_id)
    sizes = data.get("sizes") or {}
    if not isinstance(sizes, dict) or set(sizes) - set(SIZE_KEYS):
        raise _invalid("sizes")
    profile.sizes = {key: str(value).strip()[:20] for key, value in sizes.items() if str(value or "").strip()}
    profile.budget_min, profile.budget_max = (
        _money("budget_min", data.get("budget_min")),
        _money("budget_max", data.get("budget_max")),
    )
    if profile.budget_min is not None and profile.budget_max is not None and profile.budget_min > profile.budget_max:
        raise _invalid("budget_max", "below_min")
    currency = (data.get("currency") or "").upper()
    if (profile.budget_min is not None or profile.budget_max is not None) and currency not in currencies:
        raise _invalid("currency")
    profile.currency = currency if currency in currencies else ""
    colors = list(dict.fromkeys(data.get("colors") or []))
    if any(color not in ColorFamily.values for color in colors):
        raise _invalid("colors")
    occasions = list(dict.fromkeys(data.get("occasions") or []))
    if any(occasion not in Occasion.values for occasion in occasions):
        raise _invalid("occasions")
    tags = [str(tag).strip().lower()[:40] for tag in data.get("disliked_tags") or [] if str(tag).strip()]
    if len(tags) > 30:
        raise _invalid("disliked_tags", "too_many")
    profile.colors, profile.occasions, profile.disliked_tags = colors, occasions, list(dict.fromkeys(tags))
    if "personalization_enabled" in data:
        profile.personalization_enabled = bool(data["personalization_enabled"])
    profile.save()
    return profile


def reset_style_profile(*, user_id: int) -> StyleProfile:
    """Clears every preference; the personalization choice stays as the user set it."""
    profile = style_profile(user_id)
    keep = profile.personalization_enabled
    profile.delete()
    return StyleProfile.objects.create(user_id=user_id, personalization_enabled=keep)
