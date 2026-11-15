from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from apps.learning.models import Result
from apps.pedagogy.models import Chapter, Sequence


@login_required
def dashboard_home(request):
    """
    Affiche la page d'accueil et calcule les statistiques selon le rôle.
    """
    user = request.user
    context = {}

    # 1. Calcul des données pour le Concepteur
    if user.groups.filter(name='Concepteur').exists():
        context['intentions_count'] = Sequence.objects.filter(creator=user, status='PENDING').count()
        context['published_count'] = Sequence.objects.filter(creator=user, status='PUBLISHED').count()

    # 2. Calcul des données pour l'Enseignant
    if user.groups.filter(name='Enseignant').exists():
        from apps.classroom.models import Classe
        classes = Classe.objects.filter(main_teacher=user)
        context['classes_count'] = classes.count()
        context['students_count'] = sum(c.students.count() for c in classes)

    # 3. On détermine le rôle principal pour l'affichage
    if user.groups.filter(name='Régulateur').exists():
        context['role'] = "Régulateur"
    elif user.groups.filter(name='Concepteur').exists():
        context['role'] = "Concepteur"
    elif user.groups.filter(name='Enseignant').exists():
        context['role'] = "Enseignant"
    elif user.groups.filter(name='Élève').exists():
        context['role'] = "Élève"

    return render(request, 'core/dashboard_home.html', context)


@login_required
def help_page(request):
    """
    Affiche le centre d'aide adapté au rôle de l'utilisateur.
    """
    user = request.user
    role = "Visiteur"

    # On détermine le rôle pour adapter le template (help.html)
    if user.groups.filter(name='Régulateur').exists():
        role = "Régulateur"
    elif user.groups.filter(name='Concepteur').exists():
        role = "Concepteur"
    elif user.groups.filter(name='Enseignant').exists():
        role = "Enseignant"
    elif user.groups.filter(name='Élève').exists():
        role = "Élève"

    context = {
        'role': role,
    }
    return render(request, 'core/help.html', context)


@login_required
def apprenticeship_stats(request):
    # On vérifie le nouveau rôle unifié
    if not request.user.groups.filter(name='Régulateur').exists():
        return redirect('dashboard_home')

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
    total_sequences = Sequence.objects.filter(status='PUBLISHED').count()
    total_chapters = Chapter.objects.count()

    context = {
        'total_results': total_results,
        'active_students': active_students,
        'global_average': round(global_average, 1),
        'total_sequences': total_sequences,
        'total_chapters': total_chapters,
    }
    return render(request, 'core/apprenticeship_stats.html', context)