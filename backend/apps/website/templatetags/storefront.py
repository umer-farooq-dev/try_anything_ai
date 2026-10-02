"""Storefront-wide template pieces whose data lives in the console: footer pages, the analytics banner."""

from django import template

from apps.accounts import selectors as accounts_selectors
from apps.accounts.enums import ConsentPurpose
from apps.analytics import services as analytics
from apps.content import selectors as content_selectors
from apps.core.subjects import get_subject
from apps.localization import selectors as l10n

register = template.Library()


@register.simple_tag(takes_context=True)
def footer_pages(context) -> list[dict]:
    locale = getattr(context["request"], "locale", None)  # error pages render without the middleware's locale
    return content_selectors.page_links(locale.language.code if locale else l10n.defaults()[0])


@register.simple_tag(takes_context=True)
def analytics_allowed(context) -> bool:
    return analytics.analytics_allowed(get_subject(context["request"]))


@register.simple_tag(takes_context=True)
def analytics_consent_needed(context) -> bool:
    """True while the viewer has not answered the ANALYTICS policy in force (none published → never asked)."""
    request = context["request"]
    if ConsentPurpose.ANALYTICS not in accounts_selectors.consent_policies():
        return False
    subject = get_subject(request)
    if subject is None:
        return True
    state = next(s for s in accounts_selectors.consent_state(subject) if s["purpose"] == ConsentPurpose.ANALYTICS)
    return state["granted"] is None or state["policy_version"] != state["current_policy_version"]
