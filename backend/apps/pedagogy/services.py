"""Services du domaine pédagogique."""

from django.db import transaction

from .models import (
    PlannedSession,
    Sequence,
    SequenceStatus,
    Session,
    SessionActivity,
    SessionPhase,
)


@transaction.atomic
def fork_sequence(original, author, comment=""):
    """Crée une variante modifiable de `original`, prête à être retravaillée.

    Les séances et le plan prévisionnel sont copiés ; les activités sont
    seulement référencées, car une activité appartient au catalogue et peut
    servir plusieurs séquences.
    """
    variant = Sequence.objects.create(
        name=original.name,
        chapter=original.chapter,
        creator=author,
        tags=original.tags,
        objectives=original.objectives,
        modalities=original.modalities,
        parent_sequence=original,
        variant_comment=comment,
    )

    PlannedSession.objects.bulk_create(
        PlannedSession(
            sequence=variant,
            order=planned.order,
            name=planned.name,
            objective=planned.objective,
            session_type=planned.session_type,
        )
        for planned in original.planned_sessions.all()
    )

    for session in original.sessions.prefetch_related("session_activities", "phases__activity"):
        copied = Session.objects.create(
            sequence=variant,
            order=session.order,
            name=session.name,
            objective=session.objective,
            session_type=session.session_type,
            is_essential=session.is_essential,
        )
        SessionActivity.objects.bulk_create(
            SessionActivity(session=copied, activity=link.activity)
            for link in session.session_activities.all()
            if not link.activity.is_local
        )
        SessionPhase.objects.bulk_create(
            SessionPhase(
                session=copied,
                order=phase.order,
                name=phase.name,
                duration_minutes=phase.duration_minutes,
                objective=phase.objective,
                instructions=phase.instructions,
                activity=(
                    phase.activity
                    if phase.activity and not phase.activity.is_local
                    else None
                ),
            )
            for phase in session.phases.all()
        )        

    return variant


def flag_activity_sequences_for_review(activity):
    """Mark every sequence that uses this activity as changed."""
    Sequence.objects.filter(
        pk__in=activity.sessions.values("sequence_id")
    ).update(has_unreviewed_changes=True)


READ_ONLY_SEQUENCE_STATUSES = (
    SequenceStatus.VALIDEE,
    SequenceStatus.ARCHIVEE,
)


def is_sequence_read_only(sequence):
    """Return whether the sequence is a finished or archived product."""
    return sequence.status in READ_ONLY_SEQUENCE_STATUSES


def activity_is_read_only(activity):
    """Return whether the activity belongs to a finished or archived sequence."""
    return activity.sessions.filter(
        sequence__status__in=READ_ONLY_SEQUENCE_STATUSES
    ).exists()