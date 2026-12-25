import logging
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.staticfiles import finders
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET

from apps.accounts.decorators import get_user_roles, primary_role, primary_space
from apps.learning.models import Result
from apps.pedagogy.models import Activity, Chapter, Sequence

logger = logging.getLogger(__name__)


def database_is_ready():
    """Return whether a trivial query reaches the configured database."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception as exc:
        logger.warning("Database health check failed: %s", exc)
        return False
    return True


@require_GET
def healthz(request):
    """Expose a readiness probe for the container runtime."""
    if database_is_ready():
        return JsonResponse({"status": "ok"})
    return JsonResponse({"status": "unavailable"}, status=503)


@require_GET
def service_worker(request):
    """Serve the PWA service worker at the root so it controls the whole app."""
    path = finders.find("pwa/sw.js")
    if not path:
        raise Http404
    response = HttpResponse(
        Path(path).read_bytes(),
        content_type="application/javascript",
    )
    response["Cache-Control"] = "no-cache"
    response["Service-Worker-Allowed"] = "/"
    return response


@login_required
def dashboard_home(request):
    """Send the account to the home of its main space."""
    return redirect(primary_space(request.user))


@login_required
def space_home(request, space):
    """Display a space home, if the account holds its role."""
    if space not in get_user_roles(request.user):
        raise PermissionDenied

    user = request.user
    context = {'role': space}

    # 1. Regulator
    if space == 'Régulateur':
        context['pending_contents'] = Sequence.objects.filter(status='SUBMITTED').count()
        context['published'] = Sequence.objects.filter(status='VALIDATED').count()

    # 2. Concepteur
    elif space == 'Concepteur':
        context['sequences_count'] = Sequence.objects.filter(creator=user).count()
        context['validated_count'] = Sequence.objects.filter(
            creator=user, status='VALIDATED'
        ).count()
        context['shared_activities_count'] = Activity.objects.filter(
            is_local=False,
            authoring_proposals__status='ACCEPTED',
        ).distinct().count()

    # 3. Enseignant
    elif space == 'Enseignant':
        from apps.classroom.models import Classe

        classes = Classe.objects.filter(main_teacher=user)
        context['classes_count'] = classes.count()
        context['students_count'] = sum(c.students.count() for c in classes)
        # Count results for students in this teacher's classes
        context['results_count'] = Result.objects.filter(student__student_classes__in=classes).distinct().count()

    return render(request, 'core/dashboard_home.html', context)


@login_required
def help_page(request):
    """Display the help centre tailored to the user's role."""
    role = primary_role(request.user)
    home_url = reverse(primary_space(request.user))

    breadcrumbs = [
        {'label': 'Accueil', 'url': home_url},
        {'label': "Centre d'aide", 'url': None}
    ]
    context = {
        'role': role,
        'breadcrumbs': breadcrumbs
    }
    return render(request, 'core/help.html', context)


@login_required
def apprenticeship_stats(request):
    # Check the new unified role
    if not request.user.groups.filter(name__in=["Régulateur", "Concepteur"]).exists():
        return redirect("dashboard_home")

    # 1. Total quizzes completed
    total_results = Result.objects.count()

    # 2. Number of active students (distinct)
    User = get_user_model()
    active_students = User.objects.filter(results__isnull=False).distinct().count()

    # 3. Moyenne globale (Option B : total points obtenus / total points possibles)
    all_results = Result.objects.all()
    total_obtained = sum(r.score for r in all_results)
    total_possible = sum(r.max_score for r in all_results)
    
    if total_possible > 0:
        global_progress = (total_obtained / total_possible) * 100
    else:
        global_progress = 0

    # 4. Global statistics (already present)
    total_sequences = Sequence.objects.filter(status='VALIDATED').count()
    total_chapters = Chapter.objects.count()

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Suivi des apprentissages', 'url': None}
    ]

    context = {
        'total_results': total_results,
        'active_students': active_students,
        'global_progress': round(global_progress, 1),
        'total_sequences': total_sequences,
        'total_chapters': total_chapters,
        'breadcrumbs': breadcrumbs
    }
    return render(request, 'core/apprenticeship_stats.html', context)