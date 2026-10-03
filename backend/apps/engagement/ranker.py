"""P10-T03 rule-based recommendations: hard filters, then a weighted score; every result carries a reason code.

Hard filters: published, in stock, not stale (fresh offer shipping to the viewer, ADR-027), the plan's brand and
category access, nothing the shopper dislikes, already saved or is looking at. Weights and thresholds live in
RecommendationSettings (console). With personalization off, nothing the shopper did or told us is used.
"""

from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from django.db.models import Q
from django.utils import timezone

from apps.analytics import selectors as analytics
from apps.catalog import selectors as catalog
from apps.core.enums import SubjectType
from apps.core.subjects import Subject
from apps.subscriptions import selectors as plans

from .enums import ReasonCode, RecommendationContext
from .models import Favorite, RecommendationSettings, SavedLook, SavedLookItem, StyleProfile

R = ReasonCode
REASONS = {"preference": R.SAVED_SIMILAR_COLOR, "size": R.SIZE_AVAILABLE, "budget": R.IN_BUDGET,
           "compatibility": R.COMPLETES_LOOK, "freshness": R.NEW_ARRIVAL,
           "popularity": R.POPULAR_IN_CATEGORY}  # fmt: skip


@dataclass
class Pick:
    product: Any
    reason_code: str
    score: float


@dataclass
class Signals:
    """What we know about the shopper (empty when personalization is off or nobody is known)."""

    colors: set
    occasions: set
    sizes: set
    budget: tuple | None  # (min, max, currency)
    disliked: set
    anchors: list  # products the shopper saved: home "completes look" anchors
    saved: set  # product ids already favorited


EMPTY = Signals(set(), set(), set(), None, set(), [], set())


def _signals(subject: Subject | None) -> Signals:
    if subject is None:
        return EMPTY
    profile = StyleProfile.objects.filter(user_id=subject.id).first() if subject.type == SubjectType.USER else None
    if profile is not None and not profile.personalization_enabled:
        return EMPTY
    owned = {"subject_type": subject.type, "subject_id": subject.id}
    favorites = list(Favorite.objects.filter(**owned).select_related("product", "variant").order_by("-id")[:50])
    looked = list(SavedLookItem.objects.filter(look__is_editorial=False, look__subject_type=subject.type,
                                               look__subject_id=subject.id).select_related("product")[:50])  # fmt: skip
    anchors = [f.product for f in favorites] + [i.product for i in looked]
    colors = {f.variant.color_family for f in favorites if f.variant}
    colors |= {c for p in anchors for c in _colors(p)}
    budget = None
    if profile and profile.currency and (profile.budget_min is not None or profile.budget_max is not None):
        budget = (profile.budget_min, profile.budget_max, profile.currency)
    return Signals(
        colors=colors | set(profile.colors if profile else ()),
        occasions=set(profile.occasions if profile else ()),
        sizes={str(v).lower() for v in (profile.sizes if profile else {}).values()},
        budget=budget,
        disliked=set(profile.disliked_tags if profile else ()),
        anchors=anchors,
        saved={f.product_id for f in favorites},
    )


def _plan_scope(subject: Subject | None) -> Q:
    """The plan's brand/category allow rows (none of a type = all). ponytail: allow rows only — a deny row under an
    allowed category and per-user overrides are not applied here; try-on itself still checks them (ADR-016)."""
    version = plans.effective_plan_version(subject=subject) if subject else None
    if version is None:
        return Q()
    scope = Q()
    brands = list(version.brand_access.filter(allowed=True).values_list("brand_id", flat=True))
    if version.brand_access.exists():
        scope &= Q(brand_id__in=brands)
    paths = list(version.category_access.filter(allowed=True).values_list("category__path", flat=True))
    if version.category_access.exists():
        within = Q(pk__in=[])
        for path in paths:
            within |= Q(category__path=path) | Q(category__path__startswith=f"{path}/")
        scope &= within
    return scope


def _colors(product) -> set:
    return {v.color_family for v in product.variants.all()}


def _tags(product) -> set:
    attrs = product.attributes or {}
    values = [attrs.get("material"), attrs.get("pattern"), attrs.get("formality"), *(attrs.get("occasion") or [])]
    return {str(v).lower() for v in values if v} | {c.lower() for c in _colors(product)}


def _compatibility(candidate, anchor, neutrals: set, editorial: dict) -> float:
    """P10-T04: a different category that shares occasion, formality and a colour that goes with it; 1 when an
    editorial look puts the two together."""
    if candidate.category_id == anchor.category_id:
        return 0.0
    if candidate.pk in editorial.get(anchor.pk, ()):
        return 1.0
    a, b = candidate.attributes or {}, anchor.attributes or {}
    occasion = bool(set(a.get("occasion") or []) & set(b.get("occasion") or []))
    formality = bool(a.get("formality")) and a.get("formality") == b.get("formality")
    mine, theirs = _colors(candidate), _colors(anchor)
    colour = bool(mine & theirs) or bool(mine & neutrals) or bool(theirs & neutrals)
    return (occasion + formality + colour) / 3


def _editorial_pairs(product_ids: set) -> dict:
    """{anchor product id: product ids sharing an editorial look with it}."""
    pairs: dict = {}
    looks = SavedLook.objects.filter(is_editorial=True, items__product_id__in=product_ids).distinct()
    for look in looks.prefetch_related("items"):
        ids = [item.product_id for item in look.items.all()]
        for pid in ids:
            pairs.setdefault(pid, set()).update(i for i in ids if i != pid)
    return pairs


def recommend(*, subject: Subject | None, context: str, product=None, country: str | None,
              settings: RecommendationSettings, limit: int | None = None) -> list[Pick]:  # fmt: skip
    signals = _signals(subject)
    rows, _ = catalog.filter_products(catalog.public_products(country), filters={"in_stock": True}, country=country)
    rows = rows.filter(_plan_scope(subject)).exclude(pk__in=signals.saved)
    anchors = [product] if context == RecommendationContext.PDP and product is not None else signals.anchors
    if product is not None:
        rows = rows.exclude(pk=product.pk)
    editorial = _editorial_pairs({a.pk for a in anchors})
    paired = set().union(*editorial.values()) if editorial else set()
    pool = list(rows.order_by("-first_seen_at", "-id")[: settings.candidate_pool])
    pool += list(rows.filter(pk__in=paired - {p.pk for p in pool}))
    pool = [p for p in pool if not (_tags(p) & signals.disliked)]
    if not pool:
        return []
    now, since_days = timezone.now(), max((timezone.now() - catalog.new_arrival_since()).days, 1)
    popular = analytics.popularity([p.pk for p in pool], since=now - timedelta(days=settings.popularity_days))
    top = max(popular.values(), default=0) or 1
    neutrals = set(settings.neutral_colors)
    weights = {name: float(getattr(settings, f"weight_{name}")) for name in (*REASONS, "quality")}
    picks = []
    for candidate in pool:
        best, colors = candidate.best or {}, _colors(candidate)
        price = best.get("amount")
        budget = signals.budget
        values = {
            "preference": 1.0 if colors & signals.colors else (
                0.5 if set((candidate.attributes or {}).get("occasion") or []) & signals.occasions else 0.0),
            "size": 1.0 if {v.size_label.lower() for v in candidate.variants.all()} & signals.sizes else 0.0,
            "budget": 1.0 if budget and price is not None and best.get("currency") == budget[2]
            and (budget[0] is None or price >= budget[0]) and (budget[1] is None or price <= budget[1]) else 0.0,
            "compatibility": max((_compatibility(candidate, a, neutrals, editorial) for a in anchors), default=0.0),
            "freshness": max(0.0, 1 - (now - candidate.first_seen_at).days / since_days),
            "quality": candidate.quality_score / 100,
            "popularity": popular.get(candidate.pk, 0) / top,
        }  # fmt: skip
        if not colors & signals.colors:  # occasion-only preference has no reason code of its own
            reasons = {k: v for k, v in values.items() if k in REASONS and k != "preference"}
        else:
            reasons = {k: v for k, v in values.items() if k in REASONS}
        strong = {k: weights[k] * v for k, v in reasons.items() if v >= float(settings.reason_min_signal)}
        if not strong:
            continue  # never recommend without an honest reason
        reason = max(strong, key=lambda k: (strong[k], k))
        picks.append(Pick(candidate, REASONS[reason], sum(weights[k] * v for k, v in values.items())))
    picks.sort(key=lambda p: (-p.score, -p.product.pk))
    return picks[: limit or settings.rail_size]
