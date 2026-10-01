"""Product quality score (docs/04 §3.1) and the reasons a product is not public.

identity 25 · price/availability 20 · media 20 (an image ≥ 800 px on its short side) · taxonomy 15 ·
size/colour 10 · product URL 10. Image sizes are known once the media task has fetched them (P3-T09).
"""

from urllib.parse import urlsplit

from .enums import ColorFamily, RightsStatus, UnpublishedReason
from .models import Product

MIN_IMAGE_SIDE = 800
SHOWABLE = (RightsStatus.APPROVED, RightsStatus.UNKNOWN, RightsStatus.PENDING)


def score(product: Product, *, threshold: int, policy_ok: bool = True) -> tuple[int, list[str]]:
    """→ (0-100, unpublished reason codes). Reasons are empty only for a publishable product."""
    variants = list(product.variants.all())
    offers = [offer for variant in variants for offer in variant.offers.all()]
    media = [item for item in product.media.all() if item.rights_status in SHOWABLE]
    points, reasons = 0, list[str]()

    if product.brand_id and product.title.strip() and any(variant.source_variant_id for variant in variants):
        points += 25
    fresh = [offer for offer in offers if not offer.is_stale and offer.amount > 0]
    if any(offer.in_stock for offer in fresh):
        points += 20
    elif fresh:
        points += 10
    else:
        reasons.append(UnpublishedReason.NO_PRICE)
    if any(min(item.width, item.height) >= MIN_IMAGE_SIDE for item in media):
        points += 20
    if not media:
        reasons.append(UnpublishedReason.NO_MEDIA)
    if product.category.is_active:
        points += 15
    else:
        reasons.append(UnpublishedReason.NO_TAXONOMY)
    if any(variant.color_family != ColorFamily.OTHER for variant in variants):
        points += 5
    if any(variant.size_label for variant in variants):
        points += 5
    if offers and all(urlsplit(offer.product_url).scheme in ("http", "https") for offer in offers):
        points += 10
    if any(offer.affiliate_url and urlsplit(offer.affiliate_url).scheme != "https" for offer in offers):
        reasons.append(UnpublishedReason.BAD_AFFILIATE_URL)
    if not policy_ok:
        reasons.append(UnpublishedReason.NO_PERMISSION)
    if points < threshold:
        reasons.append(UnpublishedReason.LOW_QUALITY)
    return points, reasons
