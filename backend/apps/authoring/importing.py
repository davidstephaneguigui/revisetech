"""Validate and import authoring plans, shared by the web guides and MCP tools."""
import json
from pathlib import Path

from django.core.exceptions import ValidationError
from django.db import transaction
from jsonschema import Draft202012Validator

from apps.pedagogy.models import (
    Activity,
    ActivityNature,
    Sequence,
    Session,
    SessionActivity,
    SessionPhase,
)
from apps.pedagogy.services import create_activity_questions

SCHEMA_DIR = Path(__file__).resolve().parent / "schemas"

SCHEMAS = {
    "sequence": "sequence.schema.json",
    "sessions": "session.schema.json",
    "session_detail": "session-detail.schema.json",
    "activity": "activity.schema.json",
    "sequence_full": "sequence-full.schema.json",
}

PROMPT_SCHEMAS = {
    "sequence": "sequence-full.schema.json",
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
            status="DRAFT",
        )
        Session.objects.bulk_create(
            [
                Session(
                    sequence=sequence,
                    order=order,
                    name=session["name"].strip(),
                    objective=session.get("objective", ""),
                    session_type=session.get("session_type", "COURSE"),
                    is_movable=session.get("is_movable", True),
                    is_postponable=session.get("is_postponable", True),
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
                    is_movable=item.get("is_movable", True),
                    is_postponable=item.get("is_postponable", True),
                )
                for order, item in enumerate(
                    data["sessions"], start=(last_order or 0) + 1
                )
            ]
        )
        locked.has_unreviewed_changes = True
        locked.save(update_fields=["has_unreviewed_changes"])
    return created


def import_activity_plan(user, session, data):
    """Create a draft activity and its questions, attached to one session."""
    with transaction.atomic():
        sequence = Sequence.objects.select_for_update().get(
            pk=session.sequence_id
        )
        locked_session = Session.objects.select_for_update().get(pk=session.pk)
        nature = data.get("nature") or (
            ActivityNature.LEARNING
            if data["type"] == "COURSE"
            else ActivityNature.PRACTICE
        )
        activity = Activity.objects.create(
            title=data["title"].strip(),
            activity_type=data["type"],
            nature=nature,
            modalities=data.get("modalities", ""),
            context=data.get("context", ""),
            pages=data.get("pages", []),
            is_challenge=data["is_challenge"],
            difficulty=data.get("difficulty") if data["is_challenge"] else None,
            objective=data.get("objective", ""),
            content=data.get("content", ""),
            creator=user,
        )
        create_activity_questions(activity, data.get("questions", []))
        last_order = (
            locked_session.session_activities.order_by("-order")
            .values_list("order", flat=True)
            .first()
            or 0
        )
        SessionActivity.objects.create(
            session=locked_session,
            activity=activity,
            order=last_order + 1,
            is_movable=data.get("is_movable", True),
            is_postponable=data.get("is_postponable", True),
            is_deletable=data.get("is_deletable", True),
        )
        sequence.has_unreviewed_changes = True
        sequence.save(update_fields=["has_unreviewed_changes"])
    return activity


def import_sequence_full_plan(user, chapter, data):
    """Create a draft sequence, its sessions and every phase in one call."""
    planned_sessions = [
        {
            "name": session["name"],
            "objective": session.get("objective", ""),
            "session_type": session.get("session_type", "COURSE"),
            "is_movable": session.get("is_movable", True),
            "is_postponable": session.get("is_postponable", True),
        }
        for session in data["sessions"]
    ]
    sequence_plan = {
        "schema_version": 1,
        "name": data["sequence"]["name"],
        "objectives": data["sequence"].get("objectives", ""),
        "modalities": data["sequence"].get("modalities", ""),
        "tags": data["sequence"].get("tags", ""),
        "planned_sessions": planned_sessions,
    }
    with transaction.atomic():
        sequence = import_sequence_plan(user, chapter, sequence_plan)
        sessions = list(sequence.sessions.order_by("order"))
        for session, session_data in zip(sessions, data["sessions"]):
            import_session_detail(
                user,
                session,
                {
                    "schema_version": 1,
                    "phases": session_data["phases"],
                },
            )
    return sequence


def import_session_detail(user, session, data):
    """Append validated phases and draft activities to a draft session."""
    with transaction.atomic():
        sequence = Sequence.objects.select_for_update().get(pk=session.sequence_id)
        locked = Session.objects.select_for_update().get(pk=session.pk)
        last_order = (
            locked.phases.order_by("-order").values_list("order", flat=True).first()
        )
        last_activity_order = (
            locked.session_activities.order_by("-order")
            .values_list("order", flat=True)
            .first()
            or 0
        )
        created = []
        for order, phase in enumerate(data["phases"], start=(last_order or 0) + 1):
            activity = None
            activity_data = phase.get("activity")
            if activity_data:
                nature = activity_data.get("nature") or (
                    ActivityNature.LEARNING
                    if activity_data["type"] == "COURSE"
                    else ActivityNature.PRACTICE
                )
                activity = Activity.objects.create(
                    title=activity_data["title"].strip(),
                    activity_type=activity_data["type"],
                    nature=nature,
                    modalities=activity_data.get("modalities", ""),
                    context=activity_data.get("context", ""),
                    pages=activity_data.get("pages", []),
                    content=activity_data.get("content", ""),
                    creator=user,
                )
                last_activity_order += 1
                SessionActivity.objects.create(
                    session=locked,
                    activity=activity,
                    order=last_activity_order,
                    is_movable=activity_data.get("is_movable", True),
                    is_postponable=activity_data.get("is_postponable", True),
                    is_deletable=activity_data.get("is_deletable", True),
                )
                create_activity_questions(
                    activity,
                    activity_data.get("questions", []),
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
