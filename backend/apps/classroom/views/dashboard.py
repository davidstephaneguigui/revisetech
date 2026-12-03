from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.accounts.decorators import is_teacher

from ..forms import (
    ClasseForm,
)
from ..models import Classe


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
    
    context = {
        'breadcrumbs': breadcrumbs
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