"""F8 affiliate redirect (docs/05 §2.12): signed 24 h tokens per rendered offer; `/r/<token>` re-checks everything
before it records a click and sends the viewer to the merchant."""

import hashlib
import hmac
import secrets
from urllib.parse import urlsplit

from django.conf import settings
from django.core import signing
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.catalog import selectors as catalog_selectors
from apps.core.subjects import get_subject

from .enums import PageContext
from .models import AffiliateClick

SALT = "affiliate"
MAX_AGE = 24 * 60 * 60


def mint(offer, context: str = PageContext.PDP) -> str:
    """docs/04 §9 token: {offer, token id, page context}, signed, valid 24 h."""
    return signing.dumps({"o": offer.public_id, "t": secrets.token_urlsafe(18), "c": context}, salt=SALT)


def redirect_url(request, offer, context: str = PageContext.PDP) -> str:
    path = reverse("affiliate:redirect", args=[mint(offer, context)])
    return request.build_absolute_uri(path) if request is not None else path


def _allowed(url: str, domains: list[str]) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host == domain or host.endswith("." + domain) for domain in domains)


def _subject_hash(request) -> str:
    """Pseudonymous: an HMAC of the user/guest with a monthly salt, never the id itself (docs/09)."""
    subject = get_subject(request)
    if subject is None:
        return ""
    key = f"{settings.SECRET_KEY}:{timezone.now():%Y-%m}".encode()
    return hmac.new(key, f"{subject.type}:{subject.id}".encode(), hashlib.sha256).hexdigest()


def follow(request, token: str) -> str | None:
    """→ the merchant URL to send the viewer to, after recording the click; None for the redirect-error page.
    Checks: signature and age, offer still there, https destination on the source's allowed domains, and the offer
    ships to the viewer's country (unknown country passes, ADR-027)."""
    try:
        data = signing.loads(token, salt=SALT, max_age=MAX_AGE)
    except signing.BadSignature:  # also SignatureExpired
        return None
    country = request.locale.country.code if request.locale.country else None
    offer = catalog_selectors.offer_for_redirect(public_id=data.get("o", ""), country=country)
    if offer is None:
        return None
    destination = offer.affiliate_url or offer.product_url
    if not _allowed(destination, offer.source.allowed_domains):
        return None
    try:
        with transaction.atomic():
            AffiliateClick.objects.create(
                offer=offer, subject_hash=_subject_hash(request), token_id=str(data.get("t", ""))[:40],
                destination_domain=(urlsplit(destination).hostname or "")[:255],
                page_context=data.get("c") if data.get("c") in PageContext.values else PageContext.PDP,
                country=country or "",
            )  # fmt: skip
    except IntegrityError:
        pass  # the same viewer clicked the same link again: one click is enough
    return destination
