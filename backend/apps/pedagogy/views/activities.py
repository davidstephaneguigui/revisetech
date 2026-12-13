from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect

from apps.accounts.decorators import get_user_roles
from apps.classroom.models import SuggestionRead
from apps.classroom.utils import suggestions_visible_to


def can_view_unpublished(user):
    """
    Returns True if the user is allowed to see unpublished content.
    Students (and anonymous users) are not allowed.
    """
    if not user.is_authenticated:
        return False
    # Staff and superusers can always see unpublished content
    if user.is_staff or user.is_superuser:
        return True
    
    # Teachers, designers, regulators can see unpublished content
    user_roles = get_user_roles(user)
    privileged_roles = {'Enseignant', 'Concepteur', 'Régulateur', 'Administrateur'}
    return bool(user_roles & privileged_roles)


@login_required
def mark_suggestion_read(request, suggestion_id):
    """
    Marks a suggestion as read and redirects the student to the activity.
    """
    suggestion = get_object_or_404(
        suggestions_visible_to(request.user), id=suggestion_id
    )
    SuggestionRead.objects.get_or_create(
        suggestion=suggestion, student=request.user
    )
    if suggestion.session_id:
        return redirect(
            f"/eleve/classeur/sequence/{suggestion.session.sequence_id}/"
            f"?session={suggestion.session_id}"
        )
    return redirect('activity_detail', activity_id=suggestion.activity.id)