import json
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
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
from apps.accounts.decorators import is_student
from apps.classroom.utils import can_student_access_activity
from apps.learning.badges import refresh_sequence_badge
from apps.learning.catalogue import can_catalogue_access_activity
from apps.learning.preview import is_catalogue, is_read_only, resolve_subject
from apps.learning.serializers import QuizSerializer
from apps.pedagogy.models import Activity, Choice
from apps.pedagogy.views.activities import can_view_unpublished

from ..models import Result
from .challenges import is_challenge_locked, started_sequence_ids

WRITTEN_GRADING_CACHE_KEY = "written_grading_last_attempt:{}"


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
        if question.question_type == "POSITION_SLOTS":
            if isinstance(answer, list):
                graded.append((question, answer))
            continue
        try:
            graded.append((question, question.choices.get(id=answer)))
        except (Choice.DoesNotExist, ValueError, TypeError):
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
        now = timezone.now()
        cache_key = WRITTEN_GRADING_CACHE_KEY.format(request.user.pk)
        last_attempt = cache.get(cache_key)
        if last_attempt is not None and (
            now - last_attempt
            < timedelta(seconds=WRITTEN_GRADING_COOLDOWN_SECONDS)
        ):
            return JsonResponse(
                {
                    "status": "error",
                    "message": "Patiente un peu avant d'envoyer une nouvelle réponse écrite.",
                },
                status=429,
            )
        cache.set(
            cache_key,
            now,
            timeout=WRITTEN_GRADING_COOLDOWN_SECONDS,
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
        elif question.question_type == "POSITION_SLOTS":
            expected = [
                str(item.get("answer", "")).strip().casefold()
                for item in question.payload.get("positions", [])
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
        refresh_sequence_badge(
            request.user,
            activity.sessions.first().sequence,
        )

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
