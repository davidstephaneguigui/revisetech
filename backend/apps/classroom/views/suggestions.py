from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from ..models import SuggestionRead
from ..utils import suggestions_visible_to


@login_required
def suggestion_list(request):
    """Display suggestions and persistent notifications for the account."""
    suggestions = suggestions_visible_to(request.user).order_by('-created_at')
    for suggestion in suggestions:
        SuggestionRead.objects.get_or_create(
            suggestion=suggestion, student=request.user
        )

    notifications = list(
        request.user.notifications.order_by("-created_at")
    )
    request.user.notifications.filter(read_at__isnull=True).update(
        read_at=timezone.now()
    )

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Notifications', 'url': None},
    ]

    context = {
        'suggestions': suggestions,
        'notifications': notifications,
        'breadcrumbs': breadcrumbs,
    }

    return render(request, 'classroom/suggestion_list.html', context)