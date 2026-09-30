from django import template
from django.utils.html import format_html

from .. import selectors, services

register = template.Library()


def _locale(context):
    request = context.get("request")
    return getattr(request, "locale", None)


@register.simple_tag(takes_context=True)
def t(context, key, **params):
    """{% t "pdp.buy_button" %} — translated, HTML-escaped by the template engine."""
    locale = _locale(context)
    language = locale.language.code if locale else selectors.defaults()[0]
    return selectors.t(key, language=language, **params)


@register.simple_tag(takes_context=True)
def money(context, amount, currency):
    """{% money offer.amount offer.currency %} — original price plus an optional 'approx.' estimate."""
    locale = _locale(context)
    language = locale.language.code if locale else selectors.defaults()[0]
    display = locale.currency.code if locale else None
    shown = services.format_money(amount=amount, currency=currency, language=language, display_currency=display)
    if shown.estimate:
        return format_html(
            '<span class="money">{}</span> <span class="money-approx">{}</span>', shown.original, shown.estimate
        )
    return format_html('<span class="money">{}</span>', shown.original)
