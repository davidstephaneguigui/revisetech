from django.db.models import F
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.classroom.models import Classe
from apps.classroom.utils import (
    get_sequences_available_to_student,
    student_sequence_activities,
)
from apps.learning.catalogue import catalogue_activities, catalogue_sequences
from apps.learning.preview import is_catalogue, is_read_only, resolve_subject
from apps.learning.scoring import summarize_sequences
from apps.learning.serializers import StudentSequenceSerializer
from apps.pedagogy.models import Sequence

from ..models import Badge, Result, StudentSequencePlan
from .sessions import sequence_progression_locked

SECTION_ACTIVITY_TYPES = {
    "cours": ("COURSE", "TP", "WHITEBOARD"),
    "exercices": ("EXERCISE", "QUIZ", "WHITEBOARD"),
}


def section_activity_types(request):
    """Return the activity types for the section, or None without section."""
    requested = request.query_params.get("section")
    if not requested:
        return None
    return SECTION_ACTIVITY_TYPES.get(requested, ())


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_student_sequences(request):
    """Return sequences available to the student through their classes."""
    if is_catalogue(request):
        sequences = (
            catalogue_sequences()
            .select_related("chapter__matiere")
            .order_by("chapter__matiere__name", "chapter__name", "name", "pk")
        )
    else:
        sequences, plans = program_state(resolve_subject(request))
        sequences = [
            sequence
            for sequence in sequences
            if sequence.pk not in plans or not plans[sequence.pk].is_postponed
        ]

    serializer = StudentSequenceSerializer(sequences, many=True)
    return Response(serializer.data)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_student_sequence_activities(request, sequence_id):
    """List the validated activities available to the student in a sequence."""

    if is_catalogue(request):
        sequence = get_object_or_404(catalogue_sequences(), pk=sequence_id)
        activities = (
            catalogue_activities(sequence)
            .values(
                'id',
                'title',
                'activity_type',
                session_id=F('session_activities__session_id'),
                session_name=F('session_activities__session__name'),
                session_order=F('session_activities__session__order'),
            )
            .order_by('session_order', 'session_id', 'title', 'pk')
            .distinct()
        )
        types = section_activity_types(request)
        if types is not None:
            activities = activities.filter(activity_type__in=types)
        return Response(list(activities))

    subject = resolve_subject(request)

    sequence = get_object_or_404(
        get_sequences_available_to_student(subject),
        pk=sequence_id,
    )
    activities = (
        student_sequence_activities(subject, sequence)
        .values(
            'id',
            'title',
            'activity_type',
            session_id=F('session_activities__session_id'),
            session_name=F('session_activities__session__name'),
            session_order=F('session_activities__session__order'),
        )
        .order_by('session_order', 'session_id', 'title', 'pk')
        .distinct()
    )
    types = section_activity_types(request)
    if types is not None:
        activities = activities.filter(activity_type__in=types)
    return Response(list(activities))


def program_state(subject):
    """Return the student's programme in display order and its plan rows.

    A sequence without a plan row is active and lands at the end of the active
    group, in the default order: subject, chapter, name.
    """
    plans = {
        plan.sequence_id: plan
        for plan in StudentSequencePlan.objects.filter(student=subject)
    }

    def sort_key(sequence):
        plan = plans.get(sequence.pk)
        return (
            plan.is_postponed if plan else False,
            plan.position if plan and plan.position else 10**9,
            (
                sequence.program_rank
                if sequence.program_rank is not None
                else 10**9
            ),
            sequence.chapter.name,
            sequence.name,
            sequence.pk,
        )

    ordered = sorted(
        get_sequences_available_to_student(subject).select_related(
            "chapter__matiere"
        ),
        key=sort_key,
    )
    return ordered, plans


def write_program_order(subject, sequences, postponed_ids):
    """Store one position per sequence and the waiting state that goes with it."""
    for position, sequence in enumerate(sequences, start=1):
        StudentSequencePlan.objects.update_or_create(
            student=subject,
            sequence=sequence,
            defaults={
                "position": position,
                "is_postponed": sequence.pk in postponed_ids,
            },
        )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_student_progression(request):
    """List the student's programme in their personal order."""
    if is_catalogue(request):
        ordered = list(
            catalogue_sequences()
            .select_related("chapter")
            .order_by("chapter__matiere__name", "chapter__name", "name", "pk")
        )
        plans = {}
        locked_ids = set()
    else:
        subject = resolve_subject(request)
        ordered, plans = program_state(subject)
        locked_ids = set(
            Classe.objects.filter(
                students=subject,
                locked_sequences__isnull=False,
            ).values_list("locked_sequences__id", flat=True)
        )

    return Response([
        {
            "id": sequence.pk,
            "name": sequence.name,
            "chapter_name": sequence.chapter.name,
            "is_test": sequence.status == "SUBMITTED",
            "position": plans[sequence.pk].position if sequence.pk in plans else 0,
            "is_postponed": (
                plans[sequence.pk].is_postponed if sequence.pk in plans else False
            ),
            "is_locked": sequence.pk in locked_ids,
        }
        for sequence in ordered
    ])


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def api_reorder_progression(request):
    """Assign the student's order to the whole programme they send."""
    if is_read_only(request):
        return Response(
            {"error": "L'aperçu est en lecture seule."},
            status=403,
        )

    subject = resolve_subject(request)

    try:
        sequence_ids = [int(value) for value in request.data.get("sequences", [])]
    except (TypeError, ValueError):
        return Response({"error": "Ordre invalide."}, status=400)

    ordered, plans = program_state(subject)
    by_id = {sequence.pk: sequence for sequence in ordered}

    if (
        not sequence_ids
        or len(sequence_ids) != len(set(sequence_ids))
        or set(sequence_ids) != set(by_id)
    ):
        return Response({"error": "Ordre invalide."}, status=400)

    postponed_ids = {
        sequence_id
        for sequence_id, plan in plans.items()
        if plan.is_postponed
    }

    locked_ids = set(
        Classe.objects.filter(
            students=subject,
            locked_sequences__isnull=False,
        ).values_list("locked_sequences__id", flat=True)
    )
    current_indexes = {
        sequence.pk: index for index, sequence in enumerate(ordered)
    }
    for index, sequence_id in enumerate(sequence_ids):
        if (
            sequence_id in locked_ids
            and current_indexes[sequence_id] != index
        ):
            return Response(
                {"error": "Une séquence verrouillée ne peut pas être déplacée."},
                status=403,
            )

    write_program_order(
        subject,
        [by_id[sequence_id] for sequence_id in sequence_ids],
        postponed_ids,
    )
    return Response({"status": "ok", "sequences": sequence_ids})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def api_postpone_sequence(request, sequence_id):
    """Put a programme sequence in the waiting list, or bring it back."""
    if is_read_only(request):
        return Response(
            {"error": "L'aperçu est en lecture seule."},
            status=403,
        )

    subject = resolve_subject(request)
    sequence = get_object_or_404(
        get_sequences_available_to_student(subject), pk=sequence_id
    )

    postponed = request.data.get("postponed")
    if not isinstance(postponed, bool):
        return Response({"error": "État invalide."}, status=400)

    ordered, plans = program_state(subject)
    if sequence_progression_locked(subject, sequence):
        return Response(
            {"error": "Cette séquence est verrouillée par l'enseignant."},
            status=403,
        )
    ordered = [item for item in ordered if item.pk != sequence.pk]

    postponed_ids = {
        item.pk
        for item in ordered
        if item.pk in plans and plans[item.pk].is_postponed
    }
    if postponed:
        postponed_ids.add(sequence.pk)

    group = [
        item for item in ordered
        if (item.pk in postponed_ids) == postponed
    ]
    if group:
        index = ordered.index(group[-1]) + 1
    else:
        index = len(ordered) if postponed else 0

    ordered.insert(index, sequence)
    write_program_order(subject, ordered, postponed_ids)

    return Response({
        "status": "ok",
        "position": ordered.index(sequence) + 1,
        "is_postponed": postponed,
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_student_score(request):
    """Summarize the student's points, credits and badges."""

    if is_catalogue(request):
        band = {"label": "À découvrir", "color": "#dc3545"}
        return Response({
            'quizzes_done': 0,
            'completed_sequences': 0,
            'total_sequences': catalogue_sequences().count(),
            'badges': [],
            'percent': 0,
            'points_earned': 0,
            'points_total': 0,
            'credits_earned': 0,
            'credits_total': 0,
            'band': band,
            'color': band["color"],
            'has_results': False,
        })

    subject = resolve_subject(request)
    visible_sequences = list(
        Sequence.objects.filter(
            classes__students=subject,
            status='VALIDATED',
        ).distinct()
    )
    summary = summarize_sequences(subject, visible_sequences)

    quizzes_done = (
        Result.objects
        .filter(
            student=subject,
            activity__activity_type='QUIZ',
            max_score__gt=0,
        )
        .values_list('activity_id', flat=True)
        .distinct()
        .count()
    )
    badges = Badge.objects.filter(student=subject)

    return Response({
        'quizzes_done': quizzes_done,
        'completed_sequences': badges.filter(
            sequence__in=visible_sequences
        ).count(),
        'total_sequences': len(visible_sequences),
        'badges': list(
            badges.order_by('-date_obtained').values(
                'id', 'sequence__name', 'date_obtained'
            )
        ),
        'percent': summary['percent'],
        'points_earned': summary['points_earned'],
        'points_total': summary['points_total'],
        'credits_earned': summary['credits_earned'],
        'credits_total': summary['credits_total'],
        'band': summary['band'],
        'color': summary['color'],
        'has_results': summary['has_results'],
    })
