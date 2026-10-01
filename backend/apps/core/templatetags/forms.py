from django import template

register = template.Library()


@register.filter
def with_class(field, css_class: str):
    """{{ field|with_class:"form-control" }} — render a bound field's widget with Bootstrap classes (+ is-invalid)."""
    classes = f"{css_class} is-invalid" if field.errors else css_class
    return field.as_widget(attrs={"class": classes})
