"""Read side of engagement: a subject's favorites and looks, with only the products the viewer may see (ADR-027)."""

import waffle

from apps.catalog import selectors as catalog
from apps.core.subjects import Subject
from apps.localization import selectors as l10n

from . import ranker, services
from .models import Favorite, SavedLook


def _owned(subject: Subject):
    return {"subject_type": subject.type, "subject_id": subject.id}


def favorite_products(subject: Subject, country: str | None) -> list:
    """Newest first; a product no longer listed (or not shipping here) is hidden, not deleted."""
    order = list(Favorite.objects.filter(**_owned(subject)).order_by("-created_at", "-id")
                 .values_list("product_id", flat=True))  # fmt: skip
    rows = {p.pk: p for p in catalog.public_products(country).filter(pk__in=order)}
    return [rows[pk] for pk in dict.fromkeys(order) if pk in rows]


def favorite_ids(subject: Subject | None) -> set[int]:
    if subject is None:
        return set()
    return set(Favorite.objects.filter(**_owned(subject)).values_list("product_id", flat=True))


def looks(subject: Subject):
    return SavedLook.objects.filter(**_owned(subject), is_editorial=False).order_by("-updated_at", "-id")


def look_products(look: SavedLook, country: str | None) -> list[tuple]:
    """[(item, product)] in the look's order; items whose product is not visible here are skipped."""
    items = list(look.items.select_related("variant"))
    rows = {p.pk: p for p in catalog.public_products(country).filter(pk__in=[i.product_id for i in items])}
    return [(item, rows[item.product_id]) for item in items if item.product_id in rows]


def editorial_looks():
    return SavedLook.objects.filter(is_editorial=True).prefetch_related("items__product").order_by("-updated_at")


def editorial_look(public_id: str) -> SavedLook | None:
    return SavedLook.objects.filter(is_editorial=True, public_id=public_id).first()


def recommendations(*, subject: Subject | None, context: str, product=None, country: str | None, language: str,
                    limit: int | None = None) -> list[dict]:  # fmt: skip
    """[{product, reason_code, reason_text}] — empty while the `recommendations_enabled` switch is off."""
    if not waffle.switch_is_active(services.SWITCH):
        return []
    picks = ranker.recommend(subject=subject, context=context, product=product, country=country,
                             settings=services.settings_row(), limit=limit)  # fmt: skip
    texts = l10n.texts({f"engagement.reason.{p.reason_code}" for p in picks}, language=language)
    return [{"product": p.product, "reason_code": p.reason_code,
             "reason_text": texts[f"engagement.reason.{p.reason_code}"]} for p in picks]  # fmt: skip
