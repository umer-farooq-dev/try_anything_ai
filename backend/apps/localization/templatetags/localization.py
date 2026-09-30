from django import template
from django.utils.html import format_html, json_script
from django.utils.safestring import mark_safe

from .. import selectors, services
from ..registry import declared_keys

register = template.Library()


def _locale(context):
    request = context.get("request")
    return getattr(request, "locale", None)


@register.simple_tag(takes_context=True)
def t(context, key, **params):
    """{% t "pdp.buy_button" %} — translated, HTML-escaped by the template engine."""
    try:
        locale = _locale(context)
        language = locale.language.code if locale else selectors.defaults()[0]
        return selectors.t(key, language=language, **params)
    except Exception:  # noqa: BLE001 - error pages must render even when the database is down
        text = declared_keys().get(key, key)
        return text.format_map(selectors._Params(params)) if params else text


@register.simple_tag(takes_context=True)
def i18n_script(context, *namespaces):
    """<script id="i18n"> with the given namespaces' texts for static/storefront/js/i18n.js."""
    locale = _locale(context)
    language = locale.language.code if locale else selectors.defaults()[0]
    keys = [k for k in declared_keys() if k.split(".", 1)[0] in namespaces]
    return json_script({k: selectors.t(k, language=language) for k in keys}, "i18n")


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


@register.simple_tag(takes_context=True)
def alternate_links(context):
    """Canonical + hreflang alternates for every enabled language (ADR-026)."""
    request = context.get("request")
    locale = _locale(context)
    if request is None or locale is None:
        return ""
    from ..urls import localized_path

    links = [format_html('<link rel="canonical" href="{}">', request.build_absolute_uri(request.path))]
    for code in selectors.languages():
        href = request.build_absolute_uri(localized_path(request.path, code))
        links.append(format_html('<link rel="alternate" hreflang="{}" href="{}">', code, href))
    default_href = request.build_absolute_uri(localized_path(request.path, selectors.defaults()[0]))
    links.append(format_html('<link rel="alternate" hreflang="x-default" href="{}">', default_href))
    return mark_safe("\n    ".join(links))  # noqa: S308 - every part is built with format_html


@register.simple_tag(takes_context=True)
def locale_options(context):
    """Enabled languages, display currencies and countries (names translated) for the header switchers."""
    locale = _locale(context)
    language = locale.language.code if locale else selectors.defaults()[0]
    countries = [
        {"code": c.code, "name": selectors.t(f"country.{c.code}", language=language, default=c.name)}
        for c in selectors.countries().values()
    ]
    return {
        "languages": list(selectors.languages().values()),
        "currencies": [c for c in selectors.currencies().values() if c.enabled],
        "countries": sorted(countries, key=lambda c: c["name"]),
    }
