import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.decorators import is_student
from apps.classroom.utils import can_student_access_activity
from apps.learning.catalogue import can_catalogue_access_activity
from apps.learning.preview import is_catalogue, is_read_only, resolve_subject
from apps.pedagogy.models import Activity

from ..models import Result, WhiteboardSubmission


def _whiteboard_shape_count(snapshot):
    """Count the visible elements inside a whiteboard snapshot."""
    if not isinstance(snapshot, dict):
        return 0
    elements = snapshot.get("elements")
    if isinstance(elements, list):
        return sum(
            1
            for element in elements
            if isinstance(element, dict) and not element.get("isDeleted")
        )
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
