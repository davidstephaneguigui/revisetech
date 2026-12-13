from django.contrib.auth.decorators import login_required
from django.db.models import Prefetch
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.accounts.decorators import is_teacher
from apps.pedagogy.models import Sequence, Session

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


def _preparation_tabs(user):
    """Build one tab per assigned sequence, with one chip per class and session."""
    classes = Classe.objects.filter(main_teacher=user).order_by('name')
    sequences = (
        Sequence.objects
        .filter(classes__main_teacher=user)
        .select_related('chapter', 'chapter__matiere')
        .prefetch_related(
            Prefetch('classes', queryset=classes, to_attr='my_classes'),
            Prefetch(
                'sessions',
                queryset=Session.objects.order_by('order', 'id'),
                to_attr='ordered_sessions',
            ),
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

    completions = {
        (completion.session_id, completion.classe_id): completion
        for completion in SessionCompletion.objects.filter(classe__main_teacher=user)
    }

    tabs = []
    for sequence in ordered:
        rows = []
        for session in sequence.ordered_sessions:
            chips = []
            for classe in sequence.my_classes:
                completion = completions.get((session.id, classe.id))
                chips.append({
                    'classe': classe,
                    'prepared': bool(completion and completion.prepared_at),
                    'url': reverse('prepare_session', args=[classe.id, session.id]),
                })
            rows.append({
                'session': session,
                'classes': chips,
                'pending': any(not chip['prepared'] for chip in chips),
            })
        pending_count = sum(1 for row in rows if row['pending'])
        tabs.append({
            'key': f'sequence-{sequence.id}',
            'sequence': sequence,
            'classes': sequence.my_classes,
            'sessions': rows,
            'pending_count': pending_count,
            'prepared_count': len(rows) - pending_count,
        })
    return tabs


def _to_prepare(tabs):
    """Keep the sequences that still hold a session to prepare."""
    groups = [
        {**tab, 'sessions': [row for row in tab['sessions'] if row['pending']]}
        for tab in tabs
    ]
    return [group for group in groups if group['sessions']]


@login_required
@is_teacher
def teacher_preparation(request):
    """Show the sequences assigned to the teacher's classes as a grid."""
    tabs = _preparation_tabs(request.user)
    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Préparation', 'url': None},
    ]
    context = {
        'sequence_tabs': tabs,
        'pending_count': sum(tab['pending_count'] for tab in tabs),
        'breadcrumbs': breadcrumbs,
    }
    return render(request, 'classroom/teacher_preparation.html', context)


@login_required
@is_teacher
def teacher_preparation_sessions(request):
    """List the sessions to prepare, filtered by sequence through tabs."""
    tabs = _preparation_tabs(request.user)
    groups_to_prepare = _to_prepare(tabs)

    keys = {'a-preparer'} | {tab['key'] for tab in tabs}
    active_tab = request.GET.get('onglet', 'a-preparer')
    if active_tab not in keys:
        active_tab = 'a-preparer'

    if active_tab == 'a-preparer':
        visible_groups = groups_to_prepare
    else:
        visible_groups = [tab for tab in tabs if tab['key'] == active_tab]

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Préparation', 'url': reverse('teacher:preparation')},
        {'label': 'Séances', 'url': None},
    ]
    context = {
        'sequence_tabs': tabs,
        'visible_groups': visible_groups,
        'active_tab': active_tab,
        'pending_count': sum(tab['pending_count'] for tab in tabs),
        'breadcrumbs': breadcrumbs,
    }
    return render(request, 'classroom/teacher_preparation_sessions.html', context)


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