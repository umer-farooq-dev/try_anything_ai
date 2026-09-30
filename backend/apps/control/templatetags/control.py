from django import template
from django.conf import settings

from ..navigation import visible_nav

register = template.Library()


@register.simple_tag(takes_context=True)
def control_nav(context):
    return visible_nav(context["request"].user)


@register.simple_tag
def environment_name():
    return settings.ENVIRONMENT
