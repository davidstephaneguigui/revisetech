from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.accounts.activation import issue_student_activation
from apps.accounts.decorators import is_teacher
from apps.classroom.utils import (
    class_tabs,
    get_student_progress,
    get_suggestable_activities,
    get_suggestable_sessions,
    score_color,
)
from apps.learning.models import Result, StudentSequencePlan, StudentSessionPlan

from ..forms import SuggestionForm
from ..models import Classe, Suggestion


@never_cache
@login_required
@is_teacher
@require_POST
def generate_student_activation(request, student_id):
    """Generate and display a temporary activation code for a student."""
    student = get_object_or_404(get_user_model(), pk=student_id)
    code = issue_student_activation(request.user, student.pk)

    return render(
        request,
        "classroom/student_activation_code.html",
        {"student": student, "activation_code": code},
    )


@login_required
@is_teacher
def student_profile(request, student_id):
    User = get_user_model()
    student = get_object_or_404(User, id=student_id)
    
    # Sécurité : Vérifier que l'élève est bien dans une classe de l'enseignant
    teacher_classes = Classe.objects.filter(main_teacher=request.user, students=student)
    if not teacher_classes.exists():
        return HttpResponseForbidden("Vous n'avez pas accès à cet élève.")
    
    classe = teacher_classes.first() # Pour le fil d'Ariane

    # 1. Historique complet des résultats
    results = Result.objects.filter(student=student).order_by('-id')

    # 2. Répartition par matière
    subjects_stats = {}
    for res in results:
        if not res.activity: continue
        try:
            # On remonte la chaîne pour trouver la matière
            matiere_name = res.activity.sessions.first().sequence.chapter.matiere.name
            if matiere_name not in subjects_stats:
                subjects_stats[matiere_name] = {'obtained': 0, 'total': 0}
            subjects_stats[matiere_name]['obtained'] += res.score
            subjects_stats[matiere_name]['total'] += res.activity.questions.count()
        except Exception:
            pass # Ignore si la chaîne de relation est incomplète
            
    subjects_breakdown = []
    for name, stats in subjects_stats.items():
        if stats['total'] > 0:
            avg = (stats['obtained'] / stats['total']) * 20
            subjects_breakdown.append({'name': name, 'average': round(avg, 1)})

    # 3. Les suggestions
    suggestions = Suggestion.objects.filter(student=student).order_by('-id')

    form = SuggestionForm(request.POST or None)
    form.fields["activity"].queryset = get_suggestable_activities(student).order_by(
        "title"
    )
    form.fields["session"].queryset = get_suggestable_sessions(student).order_by(
        "sequence__name", "order"
    )

    if request.method == "POST" and form.is_valid():
        suggestion = form.save(commit=False)
        suggestion.teacher = request.user
        suggestion.student = student
        suggestion.save()
        messages.success(
            request,
            f"La suggestion a bien été envoyée à {student.username}.",
        )
        return redirect('student_profile', student_id=student.id)

    # 4. Ce que l'élève a mis en attente, limité aux classes de l'enseignant
    postponed_sequences = (
        StudentSequencePlan.objects.filter(
            student=student,
            is_postponed=True,
            sequence__classes__in=teacher_classes,
        )
        .select_related("sequence__chapter")
        .order_by("sequence__chapter__name", "sequence__name", "sequence__pk")
        .distinct()
    )
    postponed_sessions = (
        StudentSessionPlan.objects.filter(
            student=student,
            is_postponed=True,
            session__sequence__classes__in=teacher_classes,
        )
        .select_related("session__sequence")
        .order_by("session__sequence__name", "session__order", "session__pk")
        .distinct()
    )
    
    # Fil d'Ariane
    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes Élèves', 'url': reverse('student_directory')},
        {'label': classe.name, 'url': reverse('class_results', args=[classe.id])},
        {'label': student.username, 'url': None}
    ]

    context = {
        'student': student,
        'results': results,
        'subjects_breakdown': subjects_breakdown,
        'suggestions': suggestions,
        'form': form,
        'postponed_sequences': postponed_sequences,
        'postponed_sessions': postponed_sessions,
        'attempt_count': results.count(),
        'breadcrumbs': breadcrumbs
    }
    return render(request, 'classroom/student_profile.html', context)


@login_required
def student_results(request, student_id):
    """
    Display the results of a specific student and handle sending suggestions.
    """
    User = get_user_model()
    student = get_object_or_404(User, id=student_id)
    
    # On cherche la classe spécifique de cet élève gérée par le prof connecté
    classe = Classe.objects.filter(main_teacher=request.user, students=student).first()
    
    if not classe:
        messages.error(request, "Vous n'avez pas accès aux résultats de cet élève.")
        return redirect('teacher_classes')

    results = list(
        Result.objects
        .filter(student=student)
        .select_related('activity')
        .prefetch_related('activity__sessions__sequence')
        .order_by('-date_attempt')
    )
    
    form = SuggestionForm(request.POST or None)
    form.fields["activity"].queryset = get_suggestable_activities(student).order_by("title")
    form.fields["session"].queryset = get_suggestable_sessions(student).order_by(
        "sequence__name", "order"
    )

    session_form = SuggestionForm()
    session_form.fields["session"].queryset = form.fields["session"].queryset
    session_form.fields["message"].widget.attrs.update({
        'id': 'id_message_seance',
        'rows': 3,
        'class': 'form-control',
        'placeholder': 'Ex: Revois cette séance avant le contrôle.',
    })

    if request.method == 'POST' and form.is_valid():
        suggestion = form.save(commit=False)
        suggestion.teacher = request.user
        suggestion.student = student
        suggestion.save()
        messages.success(request, f"La suggestion a bien été envoyée à {student.username}.")
        return redirect('student_results', student_id=student.id)

    stats = get_student_progress(student)

    totals = {}
    for result in results:
        sessions = list(result.activity.sessions.all())
        if not sessions:
            continue
        sequence = sessions[0].sequence
        entry = totals.setdefault(
            sequence.id, {'sequence': sequence, 'obtained': 0, 'possible': 0}
        )
        entry['obtained'] += result.score
        entry['possible'] += result.max_score

    chart = []
    for entry in sorted(totals.values(), key=lambda item: item['sequence'].name):
        percent = (
            round(entry['obtained'] * 100 / entry['possible'])
            if entry['possible'] else 0
        )
        chart.append({
            'label': entry['sequence'].name,
            'percent': percent,
            'color': score_color(round(percent / 5, 1)),
        })

    results_list_url = (
        f"{reverse('teacher:student_results_index')}?classe={classe.id}"
    )
    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Résultats', 'url': reverse('teacher:results')},
        {'label': 'Par élève', 'url': reverse('teacher:student_results_index')},
        {'label': classe.name, 'url': results_list_url},
        {'label': f'Résultats : {student.username}', 'url': None},
    ]

    context = {
        'student': student,
        'classe': classe,
        'results': results,
        'stats': stats,
        'chart': chart,
        'form': form,
        'session_form': session_form,
        'results_list_url': results_list_url,
        'breadcrumbs': breadcrumbs,
    }
    
    return render(request, 'classroom/student_results.html', context)


@login_required
@is_teacher
def student_directory(request):
    query = request.GET.get('q', '')
    
    # On récupère tous les élèves qui sont dans au moins une classe de cet enseignant
    User = get_user_model()
    students = User.objects.filter(
        student_classes__main_teacher=request.user
    ).distinct().order_by('username')

    # Filtre de recherche
    if query:
        students = students.filter(
            Q(username__icontains=query) | 
            Q(first_name__icontains=query) | 
            Q(last_name__icontains=query)
        )

    default_class = (
        Classe.objects
        .filter(main_teacher=request.user)
        .order_by('name', 'id')
        .first()
    )
    enrollment_url = reverse('student_enrollment')
    if default_class:
        enrollment_url = f"{enrollment_url}?class_id={default_class.id}"

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes Élèves', 'url': None}
    ]

    context = {
        'students': students,
        'query': query,
        'enrollment_url': enrollment_url,
        'class_tabs': class_tabs(request.user, section='students'),
        'hide_class_form': True,
        'breadcrumbs': breadcrumbs
    }
    return render(request, 'classroom/student_directory.html', context)


