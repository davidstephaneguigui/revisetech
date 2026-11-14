from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from apps.learning.models import Result
from apps.pedagogy.models import Chapter, Sequence


@login_required
def dashboard_home(request):
    """
    Redirige l'utilisateur vers son tableau de bord en fonction de son rôle.
    """
    user = request.user

    # 1. Régulateur (fusion de Référent et Superviseur)
    if user.groups.filter(name='Régulateur').exists():
        return redirect('referee_dashboard')  # ou 'regulator_dashboard' si tu as changé le nom

    # 2. Concepteur
    if user.groups.filter(name='Concepteur').exists():
        return redirect('designer_dashboard')

    # 3. Enseignant
    if user.groups.filter(name='Enseignant').exists():
        return redirect('teacher_dashboard')

    # 4. Élève
    if user.groups.filter(name='Élève').exists():
        return redirect('student_home')

    # Si aucun rôle n'est trouvé, on affiche la page d'accueil générique
    # ou on redirige vers le login
    return redirect('login')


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