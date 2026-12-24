"""Badge award rule for a sequence."""

from apps.pedagogy.models import Activity

from .models import Badge, Result

BADGE_THRESHOLD = 0.7


def refresh_sequence_badge(student, sequence):
    """Award or remove the badge from the best results of every quiz."""
    quizzes = list(
        Activity.objects.filter(
            sessions__sequence=sequence,
            activity_type="QUIZ",
        ).distinct()
    )
    total_best_score = 0
    total_max_score = 0

    for quiz in quizzes:
        best_result = (
            Result.objects
            .filter(student=student, activity=quiz)
            .order_by("-score")
            .first()
        )
        if best_result is None:
            return None
        total_best_score += best_result.score
        total_max_score += best_result.max_score

    if total_max_score <= 0:
        return None

    if total_best_score / total_max_score >= BADGE_THRESHOLD:
        Badge.objects.get_or_create(student=student, sequence=sequence)
        return True

    Badge.objects.filter(student=student, sequence=sequence).delete()
    return False
