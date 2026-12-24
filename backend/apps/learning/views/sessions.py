from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.classroom.models import Classe, SessionCompletion
from apps.classroom.utils import get_sequences_available_to_student
from apps.learning.catalogue import catalogue_sequences
from apps.learning.preview import is_catalogue, is_read_only, resolve_subject
from apps.pedagogy.models import Session

from ..models import StudentSessionPlan

SESSION_PLAN_FAR = 10**9


def sessions_available_to_student(subject, sequence):
    """Return the sessions the student may see inside one sequence.

    Same rule as the activity list: the session is included in the
    programme of one of the student's classes, and validated unless the
    sequence is submitted by the teacher who can preview it.
    """
    student_classes = sequence.classes.filter(students=subject)
    if sequence.status == "SUBMITTED":
        student_classes = student_classes.filter(
            main_teacher_id=sequence.creator_id
        )

    filters = {
        "sequence": sequence,
        "completions__classe__in": student_classes,
        "completions__is_included": True,
    }
    if sequence.status != "SUBMITTED":
        filters["is_validated"] = True

    return Session.objects.filter(**filters).distinct()


def session_state(subject, sequence):
    """Return the student's sessions in display order and the plan rows.

    A session without a plan row is active and lands at the end of the
    active group, in the designer's order.
    """
    plans = {
        plan.session_id: plan
        for plan in StudentSessionPlan.objects.filter(student=subject)
    }

    def sort_key(session):
        plan = plans.get(session.pk)
        return (
            plan.is_postponed if plan else False,
            plan.position if plan and plan.position else SESSION_PLAN_FAR,
            session.order,
            session.pk,
        )

    ordered = sorted(sessions_available_to_student(subject, sequence), key=sort_key)
    return ordered, plans


def write_session_order(subject, sessions, postponed_ids):
    """Store one position per session and the waiting state that goes with it."""
    for position, session in enumerate(sessions, start=1):
        StudentSessionPlan.objects.update_or_create(
            student=subject,
            session=session,
            defaults={
                "position": position,
                "is_postponed": session.pk in postponed_ids,
            },
        )


def sequence_progression_locked(subject, sequence):
    """Return whether a class of the student has locked this sequence."""
    if subject is None:
        return False
    return Classe.objects.filter(
        students=subject,
        locked_sequences=sequence,
    ).exists()


def session_payload(sessions, plans, subject=None, sequence_locked=False):
    """Render the session list with locks and waiting state."""
    locked_ids = set()
    if subject is not None and sessions and not sequence_locked:
        locked_ids = set(
            SessionCompletion.objects.filter(
                classe__students=subject,
                session__in=sessions,
                is_locked=True,
            ).values_list("session_id", flat=True)
        )

    payload = []
    for session in sessions:
        locked = sequence_locked or session.pk in locked_ids
        payload.append({
            "id": session.pk,
            "name": session.name,
            "order": session.order,
            "position": plans[session.pk].position if session.pk in plans else 0,
            "is_postponed": (
                plans[session.pk].is_postponed if session.pk in plans else False
            ),
            "is_movable": session.is_movable and not locked,
            "is_postponable": session.is_postponable and not locked,
            "is_locked": locked,
        })
    return payload


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_student_sequence_sessions(request, sequence_id):
    """List the sessions of one sequence in the student's order."""
    if is_catalogue(request):
        sequence = get_object_or_404(catalogue_sequences(), pk=sequence_id)
        sessions = list(sequence.sessions.all())
        plans = {}
        subject = None
        sequence_locked = False
    else:
        subject = resolve_subject(request)
        sequence = get_object_or_404(
            get_sequences_available_to_student(subject), pk=sequence_id
        )
        sessions, plans = session_state(subject, sequence)
        sequence_locked = sequence_progression_locked(subject, sequence)

    return Response(
        session_payload(
            sessions,
            plans,
            subject=subject,
            sequence_locked=sequence_locked,
        )
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def api_reorder_sequence_sessions(request, sequence_id):
    """Assign the student's order to every session of one sequence."""
    if is_read_only(request):
        return Response(
            {"error": "L'aperçu est en lecture seule."},
            status=403,
        )

    subject = resolve_subject(request)
    sequence = get_object_or_404(
        get_sequences_available_to_student(subject), pk=sequence_id
    )

    try:
        session_ids = [int(value) for value in request.data.get("sessions", [])]
    except (TypeError, ValueError):
        return Response({"error": "Ordre invalide."}, status=400)

    ordered, plans = session_state(subject, sequence)
    by_id = {session.pk: session for session in ordered}

    if sequence_progression_locked(subject, sequence):
        return Response(
            {"error": "La progression de cette séquence est verrouillée."},
            status=403,
        )
    locked_session_ids = set(
        SessionCompletion.objects.filter(
            classe__students=subject,
            session__in=ordered,
            is_locked=True,
        ).values_list("session_id", flat=True)
    )
    fixed_ids = {
        session.pk for session in ordered if not session.is_movable
    } | locked_session_ids
    current_indexes = {
        session.pk: index for index, session in enumerate(ordered)
    }
    for index, session_id in enumerate(session_ids):
        if (
            session_id in fixed_ids
            and current_indexes[session_id] != index
        ):
            return Response(
                {"error": "Une séance verrouillée ne peut pas être déplacée."},
                status=403,
            )

    if (
        not session_ids
        or len(session_ids) != len(set(session_ids))
        or set(session_ids) != set(by_id)
    ):
        return Response({"error": "Ordre invalide."}, status=400)

    postponed_ids = {
        session.pk
        for session in ordered
        if session.pk in plans and plans[session.pk].is_postponed
    }

    write_session_order(
        subject,
        [by_id[session_id] for session_id in session_ids],
        postponed_ids,
    )
    return Response({"status": "ok", "sessions": session_ids})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def api_postpone_session(request, session_id):
    """Put a session in its sequence's waiting list, or bring it back."""
    if is_read_only(request):
        return Response(
            {"error": "L'aperçu est en lecture seule."},
            status=403,
        )

    postponed = request.data.get("postponed")
    if not isinstance(postponed, bool):
        return Response({"error": "État invalide."}, status=400)

    subject = resolve_subject(request)
    session = get_object_or_404(
        Session.objects.filter(
            sequence__in=get_sequences_available_to_student(subject)
        ).distinct(),
        pk=session_id,
    )

    if (
        sequence_progression_locked(subject, session.sequence)
        or SessionCompletion.objects.filter(
            classe__students=subject,
            session=session,
            is_locked=True,
        ).exists()
        or not session.is_postponable
    ):
        return Response(
            {"error": "Cette séance ne peut pas être mise en attente."},
            status=403,
        )

    ordered, plans = session_state(subject, session.sequence)
    if session.pk not in {item.pk for item in ordered}:
        return Response({"error": "Séance introuvable."}, status=404)

    ordered = [item for item in ordered if item.pk != session.pk]

    postponed_ids = {
        item.pk
        for item in ordered
        if item.pk in plans and plans[item.pk].is_postponed
    }
    if postponed:
        postponed_ids.add(session.pk)

    group = [
        item for item in ordered
        if (item.pk in postponed_ids) == postponed
    ]
    index = ordered.index(group[-1]) + 1 if group else len(ordered)

    ordered.insert(index, session)
    write_session_order(subject, ordered, postponed_ids)

    return Response({
        "status": "ok",
        "position": ordered.index(session) + 1,
        "is_postponed": postponed,
    })
