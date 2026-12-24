from django import template
from django.urls import reverse

from apps.accounts.decorators import home_url_name, primary_role, space_from_path
from apps.classroom.utils import suggestions_visible_to

register = template.Library()

@register.filter(name='has_group')
def has_group(user, group_name):
    """
    Checks if the user belongs to a specific group.
    """
    return user.groups.filter(name=group_name).exists()


@register.simple_tag
def get_unread_suggestions_count(user):
    """Return unread suggestions and notifications for the menu badge."""
    if user.is_authenticated:
        from apps.core.models import Notification

        suggestions = (
            suggestions_visible_to(user).exclude(reads__student=user).count()
        )
        notifications = Notification.objects.filter(
            recipient=user,
            read_at__isnull=True,
        ).count()
        return suggestions + notifications
    return 0


@register.simple_tag
def user_role(user):
    """Label of the main role, for the header badge."""
    return primary_role(user)


@register.simple_tag
def current_space(user, path):
    """Space of the current page, falling back to the account's main space."""
    return space_from_path(path) or primary_role(user)


@register.simple_tag
def space_home_url(user, path):
    """Home URL of the current space, for the banner and Home link."""
    return reverse(home_url_name(current_space(user, path)))