import json
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import F, Prefetch, Q
from django.http import HttpRequest, HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ai_services.services import (
    MAX_WRITTEN_ANSWER_LENGTH,
    WRITTEN_GRADING_COOLDOWN_SECONDS,
    WrittenAnswerError,
    score_written_answer,
)
from apps.accounts.decorators import can_enroll_as_student, is_student
from apps.accounts.models import User
from apps.classroom.enrollment import enroll_student
from apps.classroom.forms import JoinClassForm
from apps.classroom.models import Classe, SessionCompletion, Suggestion, SuggestionRead
from apps.classroom.utils import (
    can_student_access_activity,
    get_sequences_available_to_student,
    get_suggestable_activities,
    get_suggestable_sequences,
    get_suggestable_sessions,
    student_sequence_activities,
    suggestions_visible_to,
)
from apps.learning.catalogue import (
    can_catalogue_access_activity,
    catalogue_activities,
    catalogue_sequences,
)
from apps.learning.preview import (
    can_preview_catalogue,
    clear_preview,
    is_catalogue,
    is_preview,
    is_read_only,
    previewed_student,
    resolve_subject,
    set_catalogue,
    set_preview,
)
from apps.learning.scoring import summarize_sequences
from apps.learning.serializers import QuizSerializer, StudentSequenceSerializer
from apps.pedagogy.models import Activity, Choice, Sequence, Session, SessionActivity
from apps.pedagogy.views.activities import can_view_unpublished

from ..models import (
    Badge,
    Result,
    StudentSequencePlan,
    StudentSessionPlan,
    WhiteboardSubmission,
)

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


CATALOGUE_IDENTITY = {
    'firstName': 'Catalogue',
    'lastName': 'élève fictif',
    'username': 'catalogue',
    'classes': [],
}

def arena_data(student):
    """Les données que la SPA attend dans #student-hub-data."""
    return {
        'firstName': student.first_name or student.get_username(),
        'lastName': student.last_name,
        'username': student.get_username(),
        'classes': list(
            student.student_classes.order_by('name').values_list('name', flat=True)
        ),
    }


@login_required
@ensure_csrf_cookie
def student_home(request: HttpRequest) -> HttpResponse:
    if is_catalogue(request):
        return render(request, 'learning/arena.html', {
            'student_data': CATALOGUE_IDENTITY,
            'catalogue': True,
        })

    subject = previewed_student(request)
    if subject is None:
        if request.user.is_superuser or request.user.groups.filter(
            name__in=('Enseignant', 'Concepteur', 'Régulateur', 'Administrateur')
        ).exists():
            return render(request, 'learning/preview_picker.html', {
                'classes': Classe.objects.filter(
                    main_teacher=request.user
                ).prefetch_related('students'),
                'can_preview_catalogue': can_preview_catalogue(request.user),
            })
        subject = request.user
    return render(request, 'learning/arena.html', {
        'student_data': arena_data(subject),
        'previewed': subject if subject != request.user else None,
    })


@require_POST
@login_required
def preview_start(request, student_id):
    student = get_object_or_404(
        User, pk=student_id, student_classes__main_teacher=request.user
    )
    set_preview(request, student)
    return redirect('student_home')


@require_POST
@login_required
def preview_stop(request):
    clear_preview(request)
    return redirect('student_home')


@require_POST
@login_required
def preview_catalogue(request):
    if not can_preview_catalogue(request.user):
        raise PermissionDenied()
    set_catalogue(request)
    return redirect('student_home')


SESSION_PLAN_FAR = 10**9


def sessions_available_to_student(subject, sequence):
    """Return the sessions the student may see inside one sequence.

    Same rule as the activity list: the session is included in the
    programme of one of the student's classes, and validated unless the
    sequence is submitted by the teacher who can preview it.
    """
    student_classes = sequence.classes.filter(students=subject)
    if sequence.status == "SOUMISE":
        student_classes = student_classes.filter(
            main_teacher_id=sequence.creator_id
        )

    filters = {
        "sequence": sequence,
        "completions__classe__in": student_classes,
        "completions__is_included": True,
    }
    if sequence.status != "SOUMISE":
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


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_student_suggestions(request):
    """List the suggestions the student received, newest first."""
    subject = resolve_subject(request)
    sequence_ids = list(
        get_suggestable_sequences(subject).values_list("pk", flat=True)
    )
    suggestions = (
        suggestions_visible_to(subject)
        .filter(
            Q(activity_id__in=get_suggestable_activities(subject).values_list(
                "pk", flat=True
            ))
            | Q(session_id__in=get_suggestable_sessions(subject).values_list(
                "pk", flat=True
            ))
        )
        .exclude(reads__student=subject, reads__is_cleared=True)
        .select_related("teacher", "activity", "session__sequence")
        .prefetch_related(
            Prefetch(
                "reads",
                queryset=SuggestionRead.objects.filter(student=subject),
                to_attr="my_reads",
            )
        )
        .order_by("-created_at", "-pk")
    )

    payload = []
    for suggestion in suggestions:
        is_read = bool(suggestion.my_reads)
        teacher_name = (
            suggestion.teacher.get_full_name() or suggestion.teacher.username
        )
        if suggestion.session_id:
            session = suggestion.session
            payload.append({
                "id": suggestion.pk,
                "target": "session",
                "activity_id": None,
                "activity_title": f"Séance {session.order} : {session.name}",
                "activity_type": None,
                "session_id": session.pk,
                "session_name": session.name,
                "session_order": session.order,
                "sequence_id": session.sequence_id,
                "sequence_name": session.sequence.name,
                "teacher_name": teacher_name,
                "message": suggestion.message or "",
                "created_at": suggestion.created_at.isoformat(),
                "is_read": is_read,
            })
            continue

        session = (
            suggestion.activity.sessions.select_related("sequence")
            .filter(
                sequence_id__in=sequence_ids,
                session_activities__activity=suggestion.activity,
                session_activities__is_validated=True,
                is_validated=True,
                completions__classe__in=subject.student_classes.all(),
                completions__is_included=True,
            )
            .order_by("sequence_id", "pk")
            .first()
        )
        payload.append({
            "id": suggestion.pk,
            "target": "activity",
            "activity_id": suggestion.activity_id,
            "activity_title": suggestion.activity.title,
            "activity_type": suggestion.activity.activity_type,
            "session_id": None,
            "session_name": "",
            "session_order": None,
            "sequence_id": session.sequence_id if session else None,
            "sequence_name": session.sequence.name if session else None,
            "teacher_name": teacher_name,
            "message": suggestion.message or "",
            "created_at": suggestion.created_at.isoformat(),
            "is_read": is_read,
        })

    return Response(payload)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def api_mark_suggestions_read(request):
    """Mark every suggestion the student received as read."""
    if is_catalogue(request):
        return Response(
            {"error": "L'aperçu du catalogue est en lecture seule."}, status=403
        )

    if is_preview(request):
        return Response({"status": "ok", "updated": 0})

    subject = resolve_subject(request)
    updated = 0
    for suggestion in suggestions_visible_to(subject).exclude(
        reads__student=subject
    ):
        _, created = SuggestionRead.objects.get_or_create(
            suggestion=suggestion, student=subject
        )
        updated += int(created)
    return Response({"status": "ok", "updated": updated})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def api_mark_suggestion_read(request, suggestion_id):
    """Mark one suggestion the student received as read."""
    if is_catalogue(request):
        return Response(
            {"error": "L'aperçu du catalogue est en lecture seule."}, status=403
        )

    if is_preview(request):
        return Response({"status": "ok", "updated": 0})

    subject = resolve_subject(request)
    suggestion = get_object_or_404(
        suggestions_visible_to(subject), pk=suggestion_id
    )
    _, created = SuggestionRead.objects.get_or_create(
        suggestion=suggestion, student=subject
    )
    return Response({"status": "ok", "updated": int(created)})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def api_clear_read_suggestions(request):
    """Efface les suggestions que l'élève a déjà lues."""
    if is_catalogue(request):
        return Response(
            {"error": "L'aperçu du catalogue est en lecture seule."}, status=403
        )

    if is_preview(request):
        return Response({"status": "ok", "removed": 0})

    subject = resolve_subject(request)

    individual = Suggestion.objects.filter(
        student=subject, reads__student=subject
    )
    removed = individual.count()
    individual.delete()

    SuggestionRead.objects.filter(
        student=subject, suggestion__classe__isnull=False
    ).update(is_cleared=True)

    return Response({"status": "ok", "removed": removed})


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


def started_sequence_ids(student):
    """Return the sequences where the student already has a result."""
    return set(
        Result.objects.filter(student=student).values_list(
            "activity__sessions__sequence_id", flat=True
        )
    )


def is_challenge_locked(activity, started_sequences):
    """Tell whether a challenge still waits for its sequence to be started.

    A one-star challenge is always open. Two and three stars stay locked until
    the student has a result in one of the sequences that carry the activity.
    """
    if not activity.is_challenge or activity.difficulty not in (2, 3):
        return False

    return not any(
        sequence_id in started_sequences
        for sequence_id in activity.sessions.values_list("sequence_id", flat=True)
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_student_challenges(request):
    """List the challenges the student may see, with their lock state.

    A one-star challenge is always open. Two and three stars wait until the
    student has at least one result in the sequence.
    """
    subject = resolve_subject(request)
    catalogue = is_catalogue(request)

    if catalogue:
        sequences = catalogue_sequences()
        started = set()
    else:
        sequences = get_sequences_available_to_student(subject)
        started = started_sequence_ids(subject)

    links = (
        SessionActivity.objects.filter(
            activity__is_challenge=True,
            session__sequence__in=sequences,
        )
        .select_related("activity", "session__sequence")
        .order_by("activity_id", "session__sequence_id")
    )
    if catalogue:
        links = links.filter(
            activity__is_local=False,
            session__is_validated=True,
            is_validated=True,
        )

    attempts_by_activity = {}
    if not catalogue:
        for result in Result.objects.filter(
            student=subject, activity__is_challenge=True
        ).order_by("date_attempt"):
            attempts_by_activity.setdefault(result.activity_id, []).append(result)

    challenges = []
    seen = set()

    for link in links:
        activity = link.activity
        if activity.pk in seen:
            continue
        if not catalogue and not can_student_access_activity(subject, activity):
            continue

        seen.add(activity.pk)
        sequence = link.session.sequence
        locked = not catalogue and is_challenge_locked(activity, started)
        attempts = attempts_by_activity.get(activity.pk, [])
        best = max(
            attempts,
            key=lambda result: (
                result.score / result.max_score if result.max_score else 0
            ),
            default=None,
        )

        challenges.append({
            "id": activity.pk,
            "title": activity.title,
            "objective": activity.objective,
            "difficulty": activity.difficulty,
            "sequence_id": sequence.pk,
            "sequence_name": sequence.name,
            "is_locked": locked,
            "attempts": len(attempts),
            "best_score": best.score if best else None,
            "max_score": best.max_score if best else None,
            "last_attempt_at": (
                attempts[-1].date_attempt.isoformat() if attempts else None
            ),
        })

    challenges.sort(key=lambda item: (item["difficulty"] or 0, item["title"]))
    return Response(challenges)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_student_challenge_attempts(request, activity_id):
    """Return the student's attempts on a challenge, newest first."""
    activity = get_object_or_404(Activity, id=activity_id, is_challenge=True)
    subject = resolve_subject(request)

    if is_catalogue(request):
        return Response([])

    if not can_student_access_activity(subject, activity):
        return Response({"error": "Vous n’avez pas accès à ce défi."}, status=403)

    if is_challenge_locked(activity, started_sequence_ids(subject)):
        return Response(
            {"error": "Ce défi sera accessible après avoir abordé sa séquence."},
            status=403,
        )

    attempts = (
        Result.objects.filter(student=subject, activity=activity)
        .order_by("-date_attempt", "-pk")
    )

    return Response([
        {
            "score": result.score,
            "max_score": result.max_score,
            "date": result.date_attempt.isoformat(),
        }
        for result in attempts
    ])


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
            "is_test": sequence.status == "SOUMISE",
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
            status='VALIDEE',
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


@require_POST
@login_required
def api_submit_quiz(request, activity_id):
    if is_read_only(request):
        return JsonResponse(
            {
                "status": "error",
                "message": "Aperçu en lecture seule : aucune réponse ne peut être enregistrée.",
            },
            status=403,
        )
    if not is_student(request.user):
        return JsonResponse(
            {
                "status": "error",
                "message": "Seuls les élèves peuvent envoyer un quiz.",
            },
            status=403,
        )

    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"status": "error", "message": "Le quiz n'a pas pu être lu."},
            status=400,
        )

    answers = data.get('answers', {}) if isinstance(data, dict) else {}
    activity = get_object_or_404(Activity, id=activity_id)

    if not can_student_access_activity(request.user, activity):
        return JsonResponse(
            {"status": "error", "message": "Vous n’avez pas accès à ce quiz."},
            status=403,
        )

    if not is_catalogue(request) and is_challenge_locked(
        activity, started_sequence_ids(request.user)
    ):
        return JsonResponse(
            {
                "status": "error",
                "message": (
                    "Ce défi sera accessible après avoir abordé le cours et "
                    "les exercices de sa séquence."
                ),
            },
            status=403,
        )

    if not isinstance(answers, dict):
        answers = {}

    questions = activity.questions.all()
    max_score = questions.count()

    graded = []
    for question in questions:
        answer = answers.get(str(question.id))
        if not answer:
            continue
        if question.question_type == "WRITTEN":
            text = str(answer).strip()
            if len(text) > MAX_WRITTEN_ANSWER_LENGTH:
                return JsonResponse(
                    {
                        "status": "error",
                        "message": (
                            f"Ta réponse écrite dépasse {MAX_WRITTEN_ANSWER_LENGTH} caractères."
                        ),
                    },
                    status=400,
                )
            if text:
                graded.append((question, text))
            continue
        if question.question_type == "ORDER_WORDS":
            if isinstance(answer, list):
                graded.append((question, answer))
            continue
        if question.question_type == "FILL_BLANK":
            if isinstance(answer, list):
                graded.append((question, answer))
            continue     
        try:
            graded.append((question, question.choices.get(id=answer)))
        except (Choice.DoesNotExist, ValueError):
            continue

    if not graded:
        return JsonResponse(
            {
                "status": "error",
                "message": "Réponds à au moins une question avant d'envoyer le quiz.",
            },
            status=400,
        )

    if any(question.question_type == "WRITTEN" for question, _ in graded):
        threshold = timezone.now() - timedelta(seconds=WRITTEN_GRADING_COOLDOWN_SECONDS)
        if Result.objects.filter(
            student=request.user,
            date_attempt__gte=threshold,
            activity__questions__question_type="WRITTEN",
        ).exists():
            return JsonResponse(
                {
                    "status": "error",
                    "message": "Patiente un peu avant d'envoyer une nouvelle réponse écrite.",
                },
                status=429,
            )

    points = 0.0
    feedbacks = []
    for question, answer in graded:
        if question.question_type == "ORDER_WORDS":
            expected = question.payload.get("words", [])
            if answer == expected:
                points += 1
        elif question.question_type == "FILL_BLANK":
            expected = [
                str(item).strip().casefold()
                for item in question.payload.get("answers", [])
            ]
            submitted = [
                str(item).strip().casefold()
                for item in answer
            ]
            if expected and submitted == expected:
                points += 1
        elif question.question_type == "WRITTEN":
            try:
                fraction, feedback = score_written_answer(question, answer)
            except WrittenAnswerError:
                return JsonResponse(
                    {
                        "status": "error",
                        "message": "La correction écrite n'est pas disponible.",
                    },
                    status=503,
                )
            feedback = feedback.strip()
            if feedback:
                feedbacks.append({"question_id": question.id, "feedback": feedback})
            points += fraction
        elif answer.is_correct:
            points += 1

    # Half a point rounds up, so a half-right answer counts.
    score = int(points + 0.5)

    Result.objects.create(
        student=request.user,
        activity=activity,
        score=score,
        max_score=max_score
    )

    if activity.sessions.exists():
        sequence = activity.sessions.first().sequence
        sequence_quizzes = Activity.objects.filter(sessions__sequence=sequence, activity_type='QUIZ').distinct()

        total_best_score = 0
        total_max_score = 0
        has_done_all_quizzes = True

        for quiz in sequence_quizzes:
            best_result = Result.objects.filter(student=request.user, activity=quiz).order_by('-score').first()
            if best_result:
                total_best_score += best_result.score
                total_max_score += best_result.max_score
            else:
                has_done_all_quizzes = False
                break

        if has_done_all_quizzes and total_max_score > 0:
            average = total_best_score / total_max_score
            if average >= 0.7:
                Badge.objects.get_or_create(student=request.user, sequence=sequence)
            else:
                Badge.objects.filter(student=request.user, sequence=sequence).delete()

    return JsonResponse(
        {
            'status': 'success',
            'score': score,
            'max_score': max_score,
            'feedback': feedbacks,
        }
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_get_quiz(request, activity_id):
    """Return quiz data for the React frontend."""
    activity = get_object_or_404(Activity, id=activity_id)

    if activity.activity_type not in {"QUIZ", "EXERCISE"}:
        return Response(
            {"error": "Cette activité n’a pas de questions à corriger."}, status=400
        )

    if is_catalogue(request):
        allowed = can_catalogue_access_activity(activity)
        subject = None
    else:
        subject = resolve_subject(request)
        allowed = can_view_unpublished(subject) or can_student_access_activity(
            subject, activity
        )

    if not allowed:
        return Response({"error": "Vous n’avez pas accès à ce quiz."}, status=403)

    if subject is not None and is_challenge_locked(
        activity, started_sequence_ids(subject)
    ):
        return Response(
            {
                "error": (
                    "Ce défi sera accessible après avoir abordé le cours et les "
                    "exercices de sa séquence."
                )
            },
            status=403,
        )

    serializer = QuizSerializer(activity)
    return Response(serializer.data)


def _whiteboard_shape_count(snapshot):
    """Count the shapes inside a tldraw snapshot."""
    if not isinstance(snapshot, dict):
        return 0
    document = snapshot.get("document", snapshot)
    if not isinstance(document, dict):
        return 0
    store = document.get("store")
    if not isinstance(store, dict):
        return 0
    return sum(
        1
        for record in store.values()
        if isinstance(record, dict) and record.get("typeName") == "shape"
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_get_whiteboard(request, activity_id):
    """Return the student's saved whiteboard snapshot, if any."""
    activity = get_object_or_404(
        Activity,
        pk=activity_id,
        activity_type="WHITEBOARD",
    )
    subject = resolve_subject(request)

    if is_catalogue(request):
        allowed = can_catalogue_access_activity(activity)
        submission = None
    else:
        allowed = can_student_access_activity(subject, activity)
        submission = WhiteboardSubmission.objects.filter(
            student=subject,
            activity=activity,
        ).first()

    if not allowed:
        return Response(
            {"error": "Vous n’avez pas accès à ce tableau."},
            status=403,
        )

    return Response({
        "id": activity.id,
        "title": activity.title,
        "snapshot": submission.snapshot if submission else None,
        "submitted": bool(submission),
        "submitted_at": (
            submission.submitted_at.isoformat() if submission else None
        ),
    })


@require_POST
@login_required
def api_submit_whiteboard(request, activity_id):
    """Save a whiteboard snapshot and count the activity as completed."""
    if is_read_only(request):
        return JsonResponse(
            {
                "status": "error",
                "message": "Aperçu en lecture seule : aucun tableau ne peut être enregistré.",
            },
            status=403,
        )
    if not is_student(request.user):
        return JsonResponse(
            {
                "status": "error",
                "message": "Seuls les élèves peuvent enregistrer un tableau.",
            },
            status=403,
        )

    activity = get_object_or_404(
        Activity,
        pk=activity_id,
        activity_type="WHITEBOARD",
    )
    if not can_student_access_activity(request.user, activity):
        return JsonResponse(
            {
                "status": "error",
                "message": "Vous n’avez pas accès à ce tableau.",
            },
            status=403,
        )

    if len(request.body) > 2_000_000:
        return JsonResponse(
            {
                "status": "error",
                "message": "Le tableau est trop volumineux.",
            },
            status=400,
        )
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {
                "status": "error",
                "message": "Le tableau n’a pas pu être lu.",
            },
            status=400,
        )

    snapshot = data.get("snapshot") if isinstance(data, dict) else None
    if _whiteboard_shape_count(snapshot) == 0:
        return JsonResponse(
            {
                "status": "error",
                "message": "Ajoutez au moins une forme avant de terminer.",
            },
            status=400,
        )

    submission, _ = WhiteboardSubmission.objects.update_or_create(
        student=request.user,
        activity=activity,
        defaults={"snapshot": snapshot},
    )
    Result.objects.update_or_create(
        student=request.user,
        activity=activity,
        defaults={"score": 1, "max_score": 1},
    )

    return JsonResponse({
        "status": "success",
        "score": 1,
        "max_score": 1,
        "submitted_at": submission.submitted_at.isoformat(),
    })


@login_required
def join_class(request):
    """
    Allow a student to join a class using an invitation code.
    """
    if not can_enroll_as_student(request.user):
        return HttpResponseForbidden("Ce formulaire est réservé aux élèves.")

    form = JoinClassForm()

    if request.method == 'POST':
        form = JoinClassForm(request.POST)
        if form.is_valid():
            code = form.cleaned_data['code_invitation'].upper()
            try:
                classe = Classe.objects.get(code_invitation=code)
                enroll_student(classe, request.user)
                messages.success(request, f"Tu as rejoint la classe {classe.name} !")
                return redirect('student_home')
            except Classe.DoesNotExist:
                form.add_error('code_invitation', "Ce code d'invitation n'est pas valide.")

    context = {
        'form': form,
    }
    return render(request, 'learning/join_class.html', context)
