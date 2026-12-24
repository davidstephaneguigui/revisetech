from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.classroom.utils import (
    can_student_access_activity,
    get_sequences_available_to_student,
)
from apps.learning.catalogue import catalogue_sequences
from apps.learning.preview import is_catalogue, resolve_subject
from apps.pedagogy.models import Activity, SessionActivity

from ..models import Result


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
