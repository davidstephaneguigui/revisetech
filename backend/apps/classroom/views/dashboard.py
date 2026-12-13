from itertools import groupby

from django.contrib.auth.decorators import login_required
from django.db.models import Prefetch
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.accounts.decorators import is_teacher
from apps.pedagogy.models import Sequence

from ..forms import (
    ClasseForm,
)
from ..models import Classe, SessionCompletion


@login_required
@is_teacher
def teacher_dashboard(request):
    """
    Display the dashboard for teachers and handle class creation.
    """
    classes = Classe.objects.filter(main_teacher=request.user)
    form = ClasseForm()
    
    if request.method == 'POST':
        form = ClasseForm(request.POST)
        if form.is_valid():
            classe = form.save(commit=False)
            classe.main_teacher = request.user
            classe.save()
            return redirect('teacher_classes')

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes Classes', 'url': None}
    ]

    context = {
            'classes': classes,
            'form': form,
            'breadcrumbs': breadcrumbs,
    }
    
    return render(request, 'classroom/teacher_home.html', context)


@login_required
@is_teacher
def teacher_preparation(request):
    """List the sequences assigned to the teacher's classes, by chapter."""
    classes = Classe.objects.filter(main_teacher=request.user)
    prepared_sessions_count = SessionCompletion.objects.filter(
        classe__main_teacher=request.user,
        is_included=True,
    ).count()
    sequences = (
        Sequence.objects
        .filter(classes__main_teacher=request.user)
        .select_related('chapter', 'chapter__matiere')
        .prefetch_related(
            Prefetch('classes', queryset=classes, to_attr='my_classes'),
            'sessions',
        )
        .distinct()
    )
    ordered = sorted(
        sequences,
        key=lambda sequence: (
            sequence.chapter.matiere.name,
            sequence.chapter.name,
            sequence.name,
        ),
    )
    groups = [
        {'chapter': chapter, 'sequences': list(items)}
        for chapter, items in groupby(ordered, key=lambda sequence: sequence.chapter)
    ]

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Préparation', 'url': None},
    ]
    context = {
        'groups': groups,
        'prepared_sessions_count': prepared_sessions_count,
        'breadcrumbs': breadcrumbs,
    }
    return render(request, 'classroom/teacher_preparation.html', context)


@login_required
@is_teacher
def teacher_preparation_new(request):
    """Choisir la classe dans laquelle préparer une séance ou une activité."""
    classes = Classe.objects.filter(main_teacher=request.user).order_by('name')
    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Préparation', 'url': reverse('teacher:preparation')},
        {'label': 'Nouvelle préparation', 'url': None},
    ]
    context = {
        'classes': classes,
        'breadcrumbs': breadcrumbs,
    }
    return render(request, 'classroom/teacher_preparation_new.html', context)


@login_required
@is_teacher
def teacher_sessions(request):
    """Séances préparées par l'enseignant, toutes classes confondues."""
    completions = (
        SessionCompletion.objects
        .filter(classe__main_teacher=request.user, is_included=True)
        .select_related('classe', 'session', 'session__sequence')
        .order_by('classe__name', 'session__sequence__name', 'session__order')
    )
    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Préparation', 'url': reverse('teacher:preparation')},        
        {'label': 'Séances préparées', 'url': None},
    ]
    context = {
        'completions': completions,
        'breadcrumbs': breadcrumbs,
    }
    return render(request, 'classroom/teacher_sessions.html', context)