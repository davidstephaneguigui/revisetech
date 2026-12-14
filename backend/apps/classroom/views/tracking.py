"""Track the work actually done on the sequences a teacher follows."""

from collections import defaultdict

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.accounts.decorators import is_teacher
from apps.learning.models import Result
from apps.pedagogy.models import Sequence, Session, SessionActivity

from ..forms import ClasseForm, SequenceSuggestionForm
from ..models import Classe, SessionCompletion, Suggestion
from ..utils import (
    class_color,
    class_tabs,
    get_class_suggestable_sessions,
)


def _teacher_classes(user):
    """Return the classes the teacher owns, in display order."""
    return Classe.objects.filter(main_teacher=user).order_by('name')


def _sequence_cards(user):
    """Build one card per followed sequence, with its work figures."""
    classes = list(_teacher_classes(user))
    if not classes:
        return []

    sequences = list(
        Sequence.objects
        .filter(classes__in=classes)
        .select_related('chapter', 'chapter__matiere')
        .prefetch_related(
            Prefetch(
                'classes',
                queryset=Classe.objects.filter(main_teacher=user).order_by('name'),
                to_attr='my_classes',
            ),
            Prefetch(
                'sessions',
                queryset=Session.objects.order_by('order', 'id'),
            ),
        )
        .order_by('chapter__matiere__name', 'chapter__name', 'name')
        .distinct()
    )
    class_students = {
        classe.id: set(classe.students.values_list('id', flat=True))
        for classe in classes
    }
    completions = {
        (completion.session_id, completion.classe_id): completion.is_completed
        for completion in SessionCompletion.objects.filter(classe__in=classes)
    }
    worked = defaultdict(set)
    results = (
        Result.objects
        .filter(student__student_classes__in=classes)
        .values_list(
            'student_id',
            'activity__session_activities__session__sequence_id',
        )
        .distinct()
    )
    for student_id, sequence_id in results:
        if sequence_id is not None:
            worked[sequence_id].add(student_id)

    cards = []
    for sequence in sequences:
        sequence_classes = sequence.my_classes
        students = set()
        for classe in sequence_classes:
            students |= class_students.get(classe.id, set())
        done = sum(
            1
            for session in sequence.sessions.all()
            if sequence_classes
            and all(
                completions.get((session.id, classe.id))
                for classe in sequence_classes
            )
        )
        sequence_worked = worked.get(sequence.id, set())
        work_lines = [
            {
                'classe': classe,
                'worked': len(
                    class_students.get(classe.id, set()) & sequence_worked
                ),
                'total': len(class_students.get(classe.id, set())),
                'color': class_color(classe),
            }
            for classe in sequence_classes
        ]
        cards.append({
            'has_tracking': True,
            'sequence': sequence,
            'chapter': sequence.chapter,
            'session_count': len(sequence.sessions.all()),
            'done_sessions': done,
            'student_count': len(students),
            'active_students': len(students & worked.get(sequence.id, set())),
            'classes': sequence_classes,
            'work_lines': work_lines,
            'url': reverse('teacher:sequence_sessions', args=[sequence.id]),
        })
    return cards


def _session_cards(user, sequence):
    """Build one card per session, with class completion and work counts."""
    classes = list(
        sequence.classes.filter(main_teacher=user).order_by('name')
    )
    sessions = list(sequence.sessions.order_by('order', 'id'))
    students = get_user_model().objects.filter(
        student_classes__in=classes
    ).distinct()
    student_ids = set(students.values_list('id', flat=True))
    completions = {
        (completion.session_id, completion.classe_id): completion.is_completed
        for completion in SessionCompletion.objects.filter(
            session__in=sessions, classe__in=classes
        )
    }
    activities_by_session = defaultdict(set)
    links = (
        SessionActivity.objects
        .filter(session__in=sessions)
        .values_list('session_id', 'activity_id')
        .distinct()
    )
    for session_id, activity_id in links:
        activities_by_session[session_id].add(activity_id)

    worked_by_session = defaultdict(set)
    done_activities = defaultdict(set)
    results = (
        Result.objects
        .filter(
            student_id__in=student_ids,
            activity__session_activities__session__in=sessions,
        )
        .values_list(
            'student_id',
            'activity_id',
            'activity__session_activities__session_id',
        )
        .distinct()
    )
    for student_id, activity_id, session_id in results:
        worked_by_session[session_id].add(student_id)
        done_activities[session_id].add(activity_id)

    cards = []
    for session in sessions:
        cards.append({
            'session': session,
            'activity_count': len(activities_by_session[session.id]),
            'worked_activities': len(done_activities[session.id]),
            'student_count': len(student_ids),
            'worked_students': len(worked_by_session[session.id]),
            'classes': [
                {
                    'classe': classe,
                    'completed': bool(
                        completions.get((session.id, classe.id))
                    ),
                }
                for classe in classes
            ],
            'url': reverse(
                'teacher:session_detail',
                args=[sequence.id, session.id],
            ),
        })
    return cards


def _session_context(user, sequence, session):
    """Group results per activity and per student for one session."""
    classes = list(
        sequence.classes.filter(main_teacher=user).order_by('name')
    )
    links = list(
        SessionActivity.objects
        .filter(session=session)
        .select_related('activity')
        .order_by('activity__title', 'id')
    )
    activities = [link.activity for link in links]
    students = list(
        get_user_model().objects
        .filter(student_classes__in=classes)
        .distinct()
        .order_by('username')
    )
    results = (
        Result.objects
        .filter(student__in=students, activity__in=activities)
        .select_related('student', 'activity')
        .order_by('-date_attempt')
    )
    by_activity = {activity.id: {} for activity in activities}
    done_by_student = defaultdict(set)
    for result in results:
        done_by_student[result.student_id].add(result.activity_id)
        row = by_activity[result.activity_id].setdefault(
            result.student_id,
            {
                'student': result.student,
                'attempts': 0,
                'best_score': result.score,
                'best_max': result.max_score,
                'best_ratio': -1,
                'last': result.date_attempt,
            },
        )
        row['attempts'] += 1
        ratio = result.score / result.max_score if result.max_score else 0
        if ratio > row['best_ratio']:
            row['best_ratio'] = ratio
            row['best_score'] = result.score
            row['best_max'] = result.max_score

    activity_rows = [
        {
            'activity': link.activity,
            'is_validated': link.is_validated,
            'workers': sorted(
                by_activity[link.activity.id].values(),
                key=lambda worker: worker['student'].username.lower(),
            ),
        }
        for link in links
    ]

    total = len(activities)
    student_rows = []
    inactive = []
    for student in students:
        done = len(done_by_student[student.id])
        if not done:
            inactive.append(student)
            continue
        student_rows.append({
            'student': student,
            'done': done,
            'finished': total > 0 and done == total,
        })

    completions = {
        completion.classe_id: completion.is_completed
        for completion in SessionCompletion.objects.filter(
            session=session, classe__in=classes
        )
    }

    return {
        'activities_count': total,
        'students_count': len(students),
        'worked_students': len(student_rows),
        'finished_students': sum(
            1 for row in student_rows if row['finished']
        ),
        'activity_rows': activity_rows,
        'student_rows': student_rows,
        'inactive': inactive,
        'class_states': [
            {
                'classe': classe,
                'completed': completions.get(classe.id, False),
            }
            for classe in classes
        ],
    }


@login_required
@is_teacher
def teacher_sequences(request):
    """List the sequences the teacher follows with a class."""
    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes Classes', 'url': reverse('teacher:classes')},
        {'label': 'Séquences', 'url': None},
    ]
    context = {
        'cards': _sequence_cards(request.user),
        'class_tabs': class_tabs(request.user, section='sequences'),
        'hide_class_form': True,
        'class_form': ClasseForm(),
        'breadcrumbs': breadcrumbs,
    }
    return render(request, 'classroom/teacher_sequences.html', context)


@login_required
@is_teacher
def teacher_sequence_sessions(request, sequence_id):
    """List the sessions of one followed sequence."""
    sequence = get_object_or_404(
        Sequence.objects
        .filter(classes__main_teacher=request.user)
        .distinct(),
        pk=sequence_id,
    )
    classes = list(_teacher_classes(request.user))
    suggestable_ids = set()
    for classe in classes:
        suggestable_ids |= set(
            get_class_suggestable_sessions(classe)
            .filter(sequence=sequence)
            .values_list('id', flat=True)
        )
    suggestion_form = SequenceSuggestionForm(request.POST or None)
    suggestion_form.fields['classe'].queryset = Classe.objects.filter(
        pk__in=[classe.pk for classe in classes]
    )
    suggestion_form.fields['session'].queryset = (
        Session.objects.filter(pk__in=suggestable_ids)
        .order_by('order', 'id')
    )

    if request.method == 'POST':
        if suggestion_form.is_valid():
            classe = suggestion_form.cleaned_data['classe']
            Suggestion.objects.create(
                teacher=request.user,
                classe=classe,
                session=suggestion_form.cleaned_data['session'],
                message=suggestion_form.cleaned_data['message'] or '',
            )
            messages.success(
                request,
                f"La suggestion a bien été envoyée à {classe.name}.",
            )
            return redirect(
                'teacher:sequence_sessions', sequence_id=sequence.id
            )
        messages.error(
            request, "Choisissez une classe et une séance à suggérer."
        )

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes Classes', 'url': reverse('teacher:classes')},
        {'label': 'Séquences', 'url': reverse('teacher:sequences')},
        {'label': sequence.name, 'url': None},
    ]
    context = {
        'sequence': sequence,
        'cards': _session_cards(request.user, sequence),
        'suggestion_form': suggestion_form,
        'breadcrumbs': breadcrumbs,
    }
    return render(
        request, 'classroom/teacher_sequence_sessions.html', context
    )


@login_required
@is_teacher
def teacher_session_detail(request, sequence_id, session_id):
    """Show one session's activities and the work of each student."""
    sequence = get_object_or_404(
        Sequence.objects
        .filter(classes__main_teacher=request.user)
        .distinct(),
        pk=sequence_id,
    )
    session = get_object_or_404(Session, pk=session_id, sequence=sequence)
    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes Classes', 'url': reverse('teacher:classes')},
        {'label': 'Séquences', 'url': reverse('teacher:sequences')},
        {
            'label': sequence.name,
            'url': reverse('teacher:sequence_sessions', args=[sequence.id]),
        },
        {'label': session.name, 'url': None},
    ]
    context = {
        'sequence': sequence,
        'session': session,
        **_session_context(request.user, sequence, session),
        'breadcrumbs': breadcrumbs,
    }
    return render(request, 'classroom/teacher_session_detail.html', context)
