"""The Buy link of an offer. The affiliate app registers its signed redirect here at start-up (F8); catalog never
imports affiliate. Without it (or in tests that do not need it) the link is None."""

from collections.abc import Callable

_redirect: Callable[..., str] | None = None


def register_redirect(build: Callable[..., str]) -> None:
    global _redirect  # noqa: PLW0603 - one process-wide hook, set once by AffiliateConfig.ready
    _redirect = build


def redirect_url(request, offer) -> str | None:
    return _redirect(request, offer) if _redirect and offer is not None else None
