from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.classroom.models import Suggestion, SuggestionRead
from apps.classroom.utils import (
    get_suggestable_activities,
    get_suggestable_sequences,
    get_suggestable_sessions,
    suggestions_visible_to,
)
from apps.learning.preview import is_catalogue, is_preview, resolve_subject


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
    """Clear the suggestions the student has already read."""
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
