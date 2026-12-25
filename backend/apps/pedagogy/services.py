"""Pedagogy domain services."""

from django.core.files.base import ContentFile
from django.db import transaction

from .models import (
    Activity,
    Choice,
    PlannedSession,
    Question,
    Sequence,
    SequenceStatus,
    Session,
    SessionActivity,
    SessionPhase,
)


@transaction.atomic
def fork_sequence(original, author, comment=""):
    """Create an editable copy of `original`, ready to be reworked.

    Sessions and the planned schedule are copied; activities are only referenced, because an activity belongs to the catalogue and can serve several sequences.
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


def _question_feedback_fields(question_data):
    """Return the optional feedback metadata carried by a question."""
    return {
        "notion": question_data.get("notion", ""),
        "correction": question_data.get("correction", ""),
    }


def position_slots_input_mode(positions, requested=None):
    """Choose the keyboard mode for dedicated position slots."""
    answers = [
        str(position.get("answer", "")).strip() for position in positions
    ]
    numeric = bool(answers) and all(answer.isdigit() for answer in answers)
    if requested == "numeric" and numeric:
        return "numeric"
    if requested == "text":
        return "text"
    return "numeric" if numeric else "text"


def create_activity_questions(activity, questions):
    """Create typed questions and choices from a validated activity schema."""
    for question_order, question_data in enumerate(questions, start=1):
        question_type = question_data.get("question_type", "CHOICE")
        feedback = _question_feedback_fields(question_data)
        if question_type == "ORDER_WORDS":
            activity.questions.create(
                text=question_data["text"],
                order=question_order,
                question_type="ORDER_WORDS",
                payload={"words": list(question_data["words"])},
                **feedback,
            )
            continue
        if question_type == "FILL_BLANK":
            payload = {"answers": list(question_data["answers"])}
            if question_data.get("input_mode"):
                payload["input_mode"] = question_data["input_mode"]
            activity.questions.create(
                text=question_data["text"],
                order=question_order,
                question_type="FILL_BLANK",
                payload=payload,
                **feedback,
            )
            continue
        if question_type == "POSITION_SLOTS":
            positions = list(question_data["positions"])
            activity.questions.create(
                text=question_data["text"],
                order=question_order,
                question_type="POSITION_SLOTS",
                payload={
                    "positions": positions,
                    "input_mode": position_slots_input_mode(
                        positions, question_data.get("input_mode")
                    ),
                },
                **feedback,
            )
            continue
        if question_type == "WRITTEN":
            activity.questions.create(
                text=question_data["text"],
                order=question_order,
                question_type="WRITTEN",
                expected_answer=question_data["expected_answer"],
                keywords=question_data.get("keywords", ""),
                **feedback,
            )
            continue
        question = activity.questions.create(
            text=question_data["text"],
            order=question_order,
            question_type="CHOICE",
            **feedback,
        )
        Choice.objects.bulk_create(
            [
                Choice(
                    question=question,
                    text=choice["text"],
                    is_correct=choice["is_correct"],
                )
                for choice in question_data.get("choices", [])
            ]
        )
READ_ONLY_SEQUENCE_STATUSES = (
    SequenceStatus.VALIDATED,
    SequenceStatus.ARCHIVED,
)


def is_sequence_read_only(sequence):
    """Return whether the sequence is a finished or archived product."""
    return sequence.status in READ_ONLY_SEQUENCE_STATUSES


def activity_is_read_only(activity):
    """Return whether the activity belongs to a finished or archived sequence."""
    return activity.sessions.filter(
        sequence__status__in=READ_ONLY_SEQUENCE_STATUSES
    ).exists()


@transaction.atomic
def clone_activity(original, *, creator, is_local=False, classe=None):
    """Copy an activity with its file and questions into a new owned activity."""
    clone = Activity.objects.create(
        title=f"{original.title} (Copie)",
        activity_type=original.activity_type,
        is_challenge=original.is_challenge,
        difficulty=original.difficulty,
        objective=original.objective,
        content=original.content,
        external_url=original.external_url,
        is_local=is_local,
        classe=classe,
        creator=creator,
        cloned_from=original,
    )
    if original.file_upload:
        with original.file_upload.open("rb") as source:
            clone.file_upload.save(
                original.file_upload.name,
                ContentFile(source.read()),
                save=False,
            )
        clone.save(update_fields=["file_upload"])
    for question in original.questions.prefetch_related("choices"):
        copied_question = Question.objects.create(
            activity=clone,
            text=question.text,
            order=question.order,
            question_type=question.question_type,
            expected_answer=question.expected_answer,
            keywords=question.keywords,
            notion=question.notion,
            correction=question.correction,
            payload=question.payload,
        )
        Choice.objects.bulk_create(
            Choice(
                question=copied_question,
                text=choice.text,
                is_correct=choice.is_correct,
            )
            for choice in question.choices.all()
        )
    return clone