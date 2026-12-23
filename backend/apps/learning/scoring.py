"""Compute points, credits and progress bands from student results."""

from django.db.models import Q

from apps.pedagogy.models import Activity

from .models import Result

CREDIT_THRESHOLD = 0.7

PROGRESS_BANDS = (
    (1.0, "Crédit acquis", "#0d6efd"),
    (0.7, "Maîtrisé", "#198754"),
    (0.5, "Solide", "#ffc107"),
    (0.25, "En route", "#fd7e14"),
    (0.0, "À découvrir", "#dc3545"),
)


def progress_band(ratio):
    """Return the label and colour for a progression ratio between 0 and 1."""
    ratio = max(0.0, min(float(ratio or 0), 1.0))
    for threshold, label, color in PROGRESS_BANDS:
        if ratio >= threshold:
            return {"label": label, "color": color}
    return {"label": "À découvrir", "color": "#dc3545"}


def activity_points(activity, sequence):
    """Return the point weight of one activity in a sequence."""
    if activity.is_challenge:
        return {
            1: 1,
            2: 2,
            3: sequence.challenge_level3_points,
        }.get(activity.difficulty, 1)
    if activity.activity_type in {"QUIZ", "EXERCISE", "WHITEBOARD"}:
        return 1
    return 0


def scorable_activities(sequence):
    """Return the activities that contribute points to a sequence."""
    return (
        Activity.objects.filter(sessions__sequence=sequence)
        .filter(
            Q(activity_type__in=("QUIZ", "EXERCISE", "WHITEBOARD"))
            | Q(is_challenge=True)
        )
        .distinct()
    )


def _best_ratios(student, activities):
    """Return the best score ratio per activity for one student."""
    activity_ids = [activity.pk for activity in activities]
    if not activity_ids:
        return {}
    best = {}
    rows = (
        Result.objects.filter(
            student=student,
            activity_id__in=activity_ids,
            max_score__gt=0,
        )
        .values_list("activity_id", "score", "max_score")
    )
    for activity_id, score, max_score in rows:
        ratio = min(max(score / max_score, 0.0), 1.0)
        if activity_id not in best or ratio > best[activity_id]:
            best[activity_id] = ratio
    return best


def sequence_progress(student, sequence, activities=None):
    """Return the student's points, credits and palier for one sequence."""
    activities = list(
        activities if activities is not None else scorable_activities(sequence)
    )
    weights = {
        activity.pk: activity_points(activity, sequence)
        for activity in activities
    }
    total_weight = sum(weights.values())

    if total_weight <= 0:
        return {
            "ratio": 0.0,
            "percent": 0,
            "points_earned": 0,
            "points_total": sequence.points,
            "credits_earned": 0,
            "credits_total": sequence.credits,
            "credit_acquired": False,
            "has_results": False,
            "band": progress_band(0),
        }

    ratios = _best_ratios(student, activities)
    earned_weight = sum(
        weights[activity_id] * ratios.get(activity_id, 0.0)
        for activity_id in weights
    )
    ratio = earned_weight / total_weight
    credit_acquired = ratio >= CREDIT_THRESHOLD
    has_results = bool(ratios)

    return {
        "ratio": round(ratio, 4),
        "percent": round(ratio * 100),
        "points_earned": round(ratio * sequence.points),
        "points_total": sequence.points,
        "credits_earned": sequence.credits if credit_acquired else 0,
        "credits_total": sequence.credits,
        "credit_acquired": credit_acquired,
        "has_results": has_results,
        "band": progress_band(ratio),
    }


def summarize_sequences(student, sequences):
    """Aggregate points, credits and progression over several sequences."""
    sequences = list(sequences)
    points_earned = 0
    points_total = 0
    credits_earned = 0
    credits_total = 0
    has_results = False

    for sequence in sequences:
        progress = sequence_progress(student, sequence)
        points_earned += progress["points_earned"]
        points_total += progress["points_total"]
        credits_earned += progress["credits_earned"]
        credits_total += progress["credits_total"]
        has_results = has_results or progress["has_results"]

    ratio = points_earned / points_total if points_total else 0.0
    band = progress_band(ratio)
    return {
        "ratio": round(ratio, 4),
        "percent": round(ratio * 100),
        "points_earned": points_earned,
        "points_total": points_total,
        "credits_earned": credits_earned,
        "credits_total": credits_total,
        "has_results": has_results,
        "band": band,
        "color": band["color"],
    }