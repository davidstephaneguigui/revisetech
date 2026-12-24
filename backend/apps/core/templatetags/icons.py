"""Template tag rendering the project's icons.

The drawings live in one inline sprite, ``templates/partials/icon_sprite.html``,
included once per page. The tag only points at a symbol, so the Django
templates and the React islands share the same geometry.
"""
from django import template
from django.utils.html import format_html

register = template.Library()

STYLE = "vertical-align:-0.125em"


@register.simple_tag
def icon(name, css="", label=""):
    """Render one icon, decorative unless a label is given."""
    classes = f"icon {css}".strip()
    if label:
        return format_html(
            '<svg class="{}" width="1em" height="1em" viewBox="0 0 24 24"'
            ' style="{}" role="img" aria-label="{}" focusable="false">'
            '<use href="#i-{}"></use></svg>',
            classes,
            STYLE,
            label,
            name,
        )
    return format_html(
        '<svg class="{}" width="1em" height="1em" viewBox="0 0 24 24"'
        ' style="{}" aria-hidden="true" focusable="false">'
        '<use href="#i-{}"></use></svg>',
        classes,
        STYLE,
        name,
    )
