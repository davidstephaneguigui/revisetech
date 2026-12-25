from django.contrib import messages
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.decorators import is_teacher
from apps.classroom.models import Classe
from apps.classroom.utils import (
    get_assignable_sequences,
    prepare_sequence_for_class,
)

from ..models import Chapter, Matiere, Sequence, Session
from .navigation import (
    TEACHER_CATALOGUE,
    _sequence_detail,
    _session_detail,
)


@is_teacher
def contents_index(request):
    """List the assignable sequences, with the chapters as tabs."""
    scope = get_assignable_sequences(request.user)
    subjects = list(
        Matiere.objects.filter(chapters__sequences__in=scope)
        .annotate(sequence_total=Count('chapters__sequences', distinct=True))
        .order_by('-sequence_total', 'name')
    )
    subject = subjects[0] if subjects else None
    subject_id = request.GET.get('matiere', '')
    if subject_id.isdigit():
        subject = next(
            (item for item in subjects if item.pk == int(subject_id)),
            subject,
        )

    chapters = (
        list(
            Chapter.objects.filter(matiere=subject, sequences__in=scope)
            .distinct()
            .order_by('name')
        )
        if subject else []
    )
    chapter = chapters[0] if chapters else None
    chapter_id = request.GET.get('chapitre', '')
    if chapter_id.isdigit():
        chapter = next(
            (item for item in chapters if item.pk == int(chapter_id)),
            chapter,
        )

    classes = Classe.objects.filter(main_teacher=request.user).order_by('name')
    selected_class = None
    class_id = request.GET.get('classe', '')
    if class_id.isdigit():
        selected_class = classes.filter(pk=class_id).first()
    assigned_ids = (
        set(selected_class.sequences.values_list('id', flat=True))
        if selected_class else set()
    )

    def index_url(subject_id=None, chapter_id=None):
        params = []
        if len(subjects) > 1 and subject_id:
            params.append(f'matiere={subject_id}')
        if chapter_id:
            params.append(f'chapitre={chapter_id}')
        if selected_class:
            params.append(f'classe={selected_class.id}')
        query = '&'.join(params)
        url = reverse('teacher_catalogue_index')
        return f'{url}?{query}' if query else url

    sequences = (
        Sequence.objects.filter(chapter=chapter, pk__in=scope)
        .annotate(session_count=Count('sessions'))
        .order_by('name')
        if chapter else Sequence.objects.none()
    )
    sequence_cards = [
        {
            'sequence': sequence,
            'session_count': sequence.session_count,
            'assigned': sequence.pk in assigned_ids,
            'url': (
                reverse(
                    'teacher_catalogue_sequence',
                    args=[subject.id, chapter.id, sequence.id],
                )
                + (f'?classe={selected_class.id}' if selected_class else '')
            ),
        }
        for sequence in sequences
    ]

    context = {
        'catalogue': TEACHER_CATALOGUE,
        'selected_class': selected_class,
        'subject': subject,
        'subject_tabs': [
            {
                'label': item.name,
                'url': index_url(subject_id=item.id),
                'active': item.pk == subject.pk,
            }
            for item in subjects
        ] if len(subjects) > 1 else [],
        'chapter_tabs': [
            {
                'label': item.name,
                'url': index_url(subject_id=subject.id, chapter_id=item.id),
                'active': item.pk == chapter.pk,
            }
            for item in chapters
        ] if chapter else [],
        'sequence_cards': sequence_cards,
        'breadcrumbs': [
            {'label': 'Accueil', 'url': reverse('dashboard_home')},
            {'label': TEACHER_CATALOGUE['label'], 'url': None},
        ],
    }
    return render(request, 'pedagogy/teacher_catalogue.html', context)


def _teacher_trail(sequence, session=None):
    """Breadcrumb of the teacher catalogue: no subject or chapter level."""
    trail = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {
            'label': TEACHER_CATALOGUE['label'],
            'url': reverse('teacher_catalogue_index'),
        },
        {
            'label': sequence.name,
            'url': reverse(
                'teacher_catalogue_sequence',
                args=[
                    sequence.chapter.matiere_id,
                    sequence.chapter_id,
                    sequence.id,
                ],
            ),
        },
    ]
    if session is not None:
        trail.append({'label': session.name, 'url': None})
    else:
        trail[-1]['url'] = None
    return trail


@is_teacher
def sequence_detail(request, subject_id, chapter_id, sequence_id):
    sequence = get_object_or_404(
        get_assignable_sequences(request.user),
        id=sequence_id,
        chapter_id=chapter_id,
        chapter__matiere_id=subject_id,
    )
    classes = Classe.objects.filter(main_teacher=request.user).order_by("name")
    requested_class = None
    class_id = request.GET.get("classe", "")
    if class_id.isdigit():
        requested_class = classes.filter(pk=class_id).first()
    extra_context = {
        "breadcrumbs": _teacher_trail(sequence),
        "show_assignment": True,
        "teacher_classes": classes,
        "assigned_class_ids": set(
            classes.filter(sequences=sequence).values_list("id", flat=True)
        ),
        "selected_class_id": requested_class.id if requested_class else None,
        "return_class": requested_class,
    }
    return _sequence_detail(
        request,
        subject_id,
        chapter_id,
        sequence_id,
        get_assignable_sequences(request.user),
        catalogue=TEACHER_CATALOGUE,
        extra_context=extra_context,
    )


@is_teacher
def session_detail(request, subject_id, chapter_id, sequence_id, session_id):
    session = get_object_or_404(
        Session.objects.filter(
            sequence__in=get_assignable_sequences(request.user)
        ),
        id=session_id,
        sequence_id=sequence_id,
        sequence__chapter_id=chapter_id,
        sequence__chapter__matiere_id=subject_id,
    )
    return _session_detail(
        request,
        subject_id,
        chapter_id,
        sequence_id,
        session_id,
        get_assignable_sequences(request.user),
        catalogue=TEACHER_CATALOGUE,
        extra_context={
            'breadcrumbs': _teacher_trail(session.sequence, session),
        },
    )


@require_POST
@is_teacher
def assign_sequence(request, subject_id, chapter_id, sequence_id):
    """Assign an assignable sequence to one of the teacher's classes."""
    sequence = get_object_or_404(
        get_assignable_sequences(request.user),
        id=sequence_id,
        chapter_id=chapter_id,
        chapter__matiere_id=subject_id,
    )
    classe = get_object_or_404(
        Classe,
        id=request.POST.get("classe"),
        main_teacher=request.user,
    )
    if classe.sequences.filter(pk=sequence.pk).exists():
        messages.info(
            request,
            f"« {sequence.name} » est déjà affectée à {classe.name}.",
        )
    else:
        classe.sequences.add(sequence)
        messages.success(
            request,
            f"« {sequence.name} » a été affectée à {classe.name}.",
        )
    prepare_sequence_for_class(classe, sequence)
    target = reverse(
        "teacher_catalogue_sequence",
        args=[subject_id, chapter_id, sequence_id],
    )
    if request.GET.get("classe", "").isdigit():
        target = f"{target}?classe={request.GET['classe']}"
    return redirect(target)
