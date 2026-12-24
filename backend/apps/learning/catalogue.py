"""The validated catalogue, read without going through a class.

The fictitious student has no class: `classroom.utils` rules cannot apply. Here visibility is read from the validation hierarchy alone — validated sequence, validated session, validated link — and local activities, which belong to a class, are excluded.
"""

from apps.pedagogy.models import Activity, Sequence


def catalogue_sequences():
    """Validated sequences in the catalogue."""
    return Sequence.objects.filter(status="VALIDATED", needs_second_review=False)


def _validated_activities():
    return Activity.objects.filter(
        is_local=False,
        session_activities__session__sequence__status="VALIDATED",
        session_activities__session__sequence__needs_second_review=False,
        session_activities__session__is_validated=True,
        session_activities__is_validated=True,
    )


def catalogue_activities(sequence):
    """Validated global activities of a validated sequence."""
    return _validated_activities().filter(
        session_activities__session__sequence=sequence
    ).distinct()


def catalogue_all_activities():
    """Every validated global activity in the catalogue."""
    return _validated_activities().distinct()


def can_catalogue_access_activity(activity):
    """An activity is in the catalogue if it is global and validated everywhere."""
    if activity.is_local:
        return False
    return _validated_activities().filter(pk=activity.pk).exists()