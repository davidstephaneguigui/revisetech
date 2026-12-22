"""Validate and import authoring plans, shared by the web guides and MCP tools."""
import json
from pathlib import Path

from django.core.exceptions import ValidationError
from django.db import transaction
from jsonschema import Draft202012Validator

from apps.pedagogy.models import Activity, Choice, Sequence, Session, SessionPhase

SCHEMA_DIR = Path(__file__).resolve().parent / "schemas"

SCHEMAS = {
    "sequence": "sequence.schema.json",
    "sessions": "session.schema.json",
    "session_detail": "session-detail.schema.json",
    "activity": "activity.schema.json",
}


def schema_path(kind):
    """Return the path of the published schema for one document kind."""
    return SCHEMA_DIR / SCHEMAS[kind]


def validate_plan(kind, data):
    """Check one plan against its published JSON schema."""
    schema = json.loads(schema_path(kind).read_text(encoding="utf-8"))
    error = next(Draft202012Validator(schema).iter_errors(data), None)
    if error is not None:
        raise ValidationError(
            "Le JSON ne respecte pas le schéma à l’emplacement %(path)s. %(detail)s",
            params={"path": error.json_path, "detail": error.message},
        )
    return data


def import_sequence_plan(user, chapter, data):
    """Create a draft sequence and its sessions from one validated plan."""
    with transaction.atomic():
        sequence = Sequence.objects.create(
            chapter=chapter,
            creator=user,
            name=data["name"].strip(),
            tags=data.get("tags", ""),
            objectives=data.get("objectives", ""),
            modalities=data.get("modalities", ""),
            status="EN_COURS",
        )
        Session.objects.bulk_create(
            [
                Session(
                    sequence=sequence,
                    order=order,
                    name=session["name"].strip(),
                    objective=session.get("objective", ""),
                    session_type=session.get("session_type", "COURSE"),
                )
                for order, session in enumerate(data["planned_sessions"], start=1)
            ]
        )
    return sequence


def append_sessions(user, sequence, data):
    """Append validated sessions to a draft sequence and flag it for review."""
    with transaction.atomic():
        locked = Sequence.objects.select_for_update().get(pk=sequence.pk)
        last_order = (
            locked.sessions.order_by("-order").values_list("order", flat=True).first()
        )
        created = Session.objects.bulk_create(
            [
                Session(
                    sequence=locked,
                    order=order,
                    name=item["name"].strip(),
                    objective=item.get("objective", ""),
                    session_type=item.get("session_type", "COURSE"),
                )
                for order, item in enumerate(
                    data["sessions"], start=(last_order or 0) + 1
                )
            ]
        )
        locked.has_unreviewed_changes = True
        locked.save(update_fields=["has_unreviewed_changes"])
    return created


def import_session_detail(user, session, data):
    """Append validated phases and draft activities to a draft session."""
    with transaction.atomic():
        sequence = Sequence.objects.select_for_update().get(pk=session.sequence_id)
        locked = Session.objects.select_for_update().get(pk=session.pk)
        last_order = (
            locked.phases.order_by("-order").values_list("order", flat=True).first()
        )
        created = []
        for order, phase in enumerate(data["phases"], start=(last_order or 0) + 1):
            activity = None
            activity_data = phase.get("activity")
            if activity_data:
                activity = Activity.objects.create(
                    title=activity_data["title"].strip(),
                    activity_type=activity_data["type"],
                    content=activity_data.get("content", ""),
                    creator=user,
                )
                activity.sessions.add(locked)
                for question_order, question_data in enumerate(
                    activity_data.get("questions", []), start=1
                ):
                    question = activity.questions.create(
                        text=question_data["text"],
                        order=question_order,
                        question_type=question_data.get("question_type", "CHOICE"),
                        expected_answer=question_data.get("expected_answer", ""),
                        keywords=question_data.get("keywords", ""),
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
            created.append(
                SessionPhase.objects.create(
                    session=locked,
                    order=order,
                    name=phase["name"].strip(),
                    duration_minutes=phase.get("duration_minutes"),
                    objective=phase.get("objective", ""),
                    instructions=phase["instructions"],
                    activity=activity,
                )
            )
        sequence.has_unreviewed_changes = True
        sequence.save(update_fields=["has_unreviewed_changes"])
    return created
