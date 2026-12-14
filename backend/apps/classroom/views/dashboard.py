from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Prefetch
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.accounts.decorators import is_teacher
from apps.learning.models import Result
from apps.pedagogy.models import Sequence, Session

from ..forms import (
    ClasseForm,
)
from ..models import Classe, SessionCompletion
from ..utils import class_tabs


@login_required
@is_teacher
def teacher_dashboard(request):
    """Show the class hub: a tab per class, and the global overview on Toutes."""
    classes = Classe.objects.filter(main_teacher=request.user).order_by('name')
    form = ClasseForm(request.POST or None)

    if request.method == 'POST' and form.is_valid():
        classe = form.save(commit=False)
        classe.main_teacher = request.user
        classe.save()
        return redirect('class_detail', class_id=classe.id)

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes Classes', 'url': None}
    ]

    context = {
        'classe': None,
        'classes': classes,
        'class_tabs': class_tabs(request.user),
        'class_form': form,
        'sequences_count': (
            Sequence.objects
            .filter(classes__main_teacher=request.user)
            .distinct()
            .count()
        ),
        'students_count': (
            get_user_model().objects
            .filter(student_classes__main_teacher=request.user)
            .distinct()
            .count()
        ),
        'results_count': (
            Result.objects
            .filter(student__student_classes__main_teacher=request.user)
            .distinct()
            .count()
        ),
        'breadcrumbs': breadcrumbs,
    }

    return render(request, 'classroom/class_hub.html', context)


def preparation_color(prepared, total):
    """Return the colour of a prepared/total ratio: green, orange or red."""
    if total and prepared == total:
        return '#198754'
    if prepared and prepared * 3 >= total:
        return '#fd7e14'
    return '#dc3545'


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
                'class_count': len(chips),
                'prepared_count': sum(
                    1 for chip in chips if chip['prepared']
                ),
                'ready': bool(chips) and all(
                    chip['prepared'] for chip in chips
                ),
                'url': next(
                    (chip['url'] for chip in chips if not chip['prepared']),
                    chips[0]['url'] if chips else '',
                ),
            })
        total = len(rows)
        pending_count = sum(1 for row in rows if row['pending'])
        prepared_count = total - pending_count
        tabs.append({
            'key': f'sequence-{sequence.id}',
            'sequence': sequence,
            'classes': sequence.my_classes,
            'sessions': rows,
            'pending_count': pending_count,
            'session_count': total,
            'prepared_count': prepared_count,
            'prepared_percent': (
                round(100 * prepared_count / total) if total else 0
            ),
            'readiness_color': preparation_color(prepared_count, total),
            'current_session': next(
                (row['session'] for row in rows if row['pending']), None
            ),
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