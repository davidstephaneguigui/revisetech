import logging

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET

from apps.accounts.decorators import get_user_roles, primary_role, primary_space
from apps.learning.models import Result
from apps.pedagogy.models import Chapter, Sequence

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


@login_required
def dashboard_home(request):
    """Renvoie le compte vers l'accueil de son espace principal."""
    return redirect(primary_space(request.user))


@login_required
def space_home(request, space):
    """Affiche l'accueil d'un espace, si le compte en porte le rôle."""
    if space not in get_user_roles(request.user):
        raise PermissionDenied

    user = request.user
    context = {'role': space}

    # 1. Régulateur
    if space == 'Régulateur':
        context['pending_intentions'] = Sequence.objects.filter(status='EN_COURS').count()
        context['pending_contents'] = Sequence.objects.filter(status='SOUMISE').count()
        context['published'] = Sequence.objects.filter(status='VALIDEE').count()

    # 2. Concepteur
    elif space == 'Concepteur':
        # Les quatre anciennes catégories se replient sur les quatre états :
        # les compteurs seront redéfinis au lot 4.
        context['intentions_count'] = Sequence.objects.filter(creator=user, status='EN_COURS').count()
        context['in_progress_count'] = Sequence.objects.filter(creator=user, status='SOUMISE').count()
        context['validated_count'] = Sequence.objects.filter(creator=user, status='VALIDEE').count()
        context['published_count'] = Sequence.objects.filter(creator=user, status='VALIDEE').count()

    # 3. Enseignant
    elif space == 'Enseignant':
        from apps.classroom.models import Classe

        classes = Classe.objects.filter(main_teacher=user)
        context['classes_count'] = classes.count()
        context['students_count'] = sum(c.students.count() for c in classes)
        # Compte les résultats des élèves qui sont dans les classes de ce prof
        context['results_count'] = Result.objects.filter(student__student_classes__in=classes).distinct().count()

    return render(request, 'core/dashboard_home.html', context)


@login_required
def help_page(request):
    """
    Affiche le centre d'aide adapté au rôle de l'utilisateur.
    """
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
    # On vérifie le nouveau rôle unifié
    if not request.user.groups.filter(name__in=["Régulateur", "Concepteur"]).exists():
        return redirect("dashboard_home")

    # 1. Total des quiz réalisés
    total_results = Result.objects.count()

    # 2. Nombre d'élèves actifs (distinct)
    User = get_user_model()
    active_students = User.objects.filter(results__isnull=False).distinct().count()

    # 3. Moyenne globale (Option B : total points obtenus / total points possibles)
    all_results = Result.objects.all()
    total_obtained = sum(r.score for r in all_results)
    total_possible = sum(r.max_score for r in all_results)
    
    if total_possible > 0:
        global_average = (total_obtained / total_possible) * 5
    else:
        global_average = 0

    # 4. Statistiques générales (déjà présentes)
    total_sequences = Sequence.objects.filter(status='VALIDEE').count()
    total_chapters = Chapter.objects.count()

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Suivi des apprentissages', 'url': None}
    ]

    context = {
        'total_results': total_results,
        'active_students': active_students,
        'global_average': round(global_average, 1),
        'total_sequences': total_sequences,
        'total_chapters': total_chapters,
        'breadcrumbs': breadcrumbs
    }
    return render(request, 'core/apprenticeship_stats.html', context)