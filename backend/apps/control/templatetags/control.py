from django import template
from django.conf import settings

from ..navigation import ADVANCED, visible_nav

register = template.Library()


@register.simple_tag(takes_context=True)
def control_nav(context, advanced=False):
    return visible_nav(context["request"].user, advanced=advanced)


@register.simple_tag(takes_context=True)
def advanced_open(context) -> bool:
    """Keep "Advanced settings" expanded while one of its pages is open."""
    match = getattr(context["request"], "resolver_match", None)
    return bool(match and match.view_name in ADVANCED)


@register.simple_tag
def environment_name():
    return settings.ENVIRONMENT
