from django import template

from apps.accounts.decorators import primary_role, primary_space
from apps.classroom.models import Suggestion

register = template.Library()

@register.filter(name='has_group')
def has_group(user, group_name):
    """
    Checks if the user belongs to a specific group.
    """
    return user.groups.filter(name=group_name).exists()


@register.simple_tag
def get_unread_suggestions_count(user):
    """
    Returns the number of unread suggestions for a given user.
    """
    if user.is_authenticated:
        return Suggestion.objects.filter(student=user, is_read=False).count()
    return 0


@register.simple_tag
def user_role(user):
    """Libellé du rôle principal, pour le cartouche."""
    return primary_role(user)


@register.simple_tag
def user_space(user):
    """Nom d'URL de l'espace principal, pour l'Accueil du menu."""
    return primary_space(user)


@register.filter(name='startswith')
def startswith(value, prefix):
    """Vrai si la valeur commence par le préfixe, pour l'espace actif."""
    return value.startswith(prefix)