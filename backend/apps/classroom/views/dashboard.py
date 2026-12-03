from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.accounts.decorators import is_teacher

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
def teacher_preparations(request):
    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes préparations', 'url': None} # Dernier élément, non cliquable
    ]
    
    prepared_sessions_count = SessionCompletion.objects.filter(
        classe__main_teacher=request.user,
        is_included=True,
    ).count()
    context = {
        'breadcrumbs': breadcrumbs,
        'prepared_sessions_count': prepared_sessions_count,
    }
    return render(request, 'classroom/teacher_preparations.html', context)


@login_required
@is_teacher
def teacher_preparation_new(request):
    """Choisir la classe dans laquelle préparer une séance ou une activité."""
    classes = Classe.objects.filter(main_teacher=request.user).order_by('name')
    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes préparations', 'url': reverse('teacher_contents')},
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
        {'label': 'Mes préparations', 'url': reverse('teacher_contents')},
        {'label': 'Séances préparées', 'url': None},
    ]
    context = {
        'completions': completions,
        'breadcrumbs': breadcrumbs,
    }
    return render(request, 'classroom/teacher_sessions.html', context)