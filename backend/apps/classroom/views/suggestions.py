from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.urls import reverse

from ..models import SuggestionRead
from ..utils import suggestions_visible_to


@login_required
def suggestion_list(request):
    """
    Display all suggestions received by the student.
    """
    # Fetch all suggestions for the student, most recent first
    suggestions = suggestions_visible_to(request.user).order_by('-created_at')

    # Mark all as read when the student opens the list
    for suggestion in suggestions:
        SuggestionRead.objects.get_or_create(
            suggestion=suggestion, student=request.user
        )

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes Préparations', 'url': reverse('teacher_contents')},
        {'label': 'Suggestions', 'url': None}
    ]
    
    context = {
        'suggestions': suggestions,
        'breadcrumbs': breadcrumbs
    }
    
    return render(request, 'classroom/suggestion_list.html', context)

