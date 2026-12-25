"""Read-only MCP tools for the designer workspace.

The server is launched by ``manage.py mcp`` over stdio and bound to one
designer account: every query is scoped to that account's own sequences.
The schemas and prompts are the same files the web guides serve.
"""
from django.core.exceptions import ValidationError
from django.db.models import Count
from django.urls import reverse
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from apps.accounts.decorators import get_user_roles
from apps.authoring import importing
from apps.authoring.prompts import prompt_text
from apps.pedagogy.models import Chapter, Sequence, Session

SCHEMA_DIR = importing.SCHEMA_DIR

SCHEMAS = importing.PROMPT_SCHEMAS

INSTRUCTIONS = (
    "Revisetech authoring workspace. Read the JSON schema and the prompt of an "
    "authoring document (sequence, sessions, session_detail or activity), read "
    "the designer's chapters and sequences, and import a validated plan as a "
    "draft owned by the designer. A complete sequence is one JSON document with "
    "the sequence, every session, its phases and its activities: prefer "
    "import_sequence_full so the sequence is never empty for students. Never "
    "submit or publish. Answer in French."
)

UNKNOWN_KIND = (
    "Unknown kind. Expected: sequence, sessions, session_detail or activity."
)


def require_designer(user):
    """Refuse any account that does not hold the Concepteur role."""
    if "Concepteur" not in get_user_roles(user):
        raise ToolError("This account does not hold the Concepteur role.")


def get_schema(kind):
    """Return the JSON schema text of one authoring document."""
    if kind == "sequence_full":
        kind = "sequence"
    filename = SCHEMAS.get(kind)
    if filename is None:
        raise ToolError(UNKNOWN_KIND)
    return (SCHEMA_DIR / filename).read_text(encoding="utf-8")


def editable_sessions(user):
    """Draft sessions of the account, the scope the web guides use."""
    return Session.objects.filter(sequence__creator=user, sequence__status="DRAFT")


def get_prompt(user, kind, session_id=None):
    """Return the prompt text of one authoring document."""
    if kind == "sequence_full":
        kind = "sequence"
    if kind == "session_detail":
        if session_id is None:
            raise ToolError("session_id is required for the session_detail prompt.")
        session = editable_sessions(user).filter(pk=session_id).first()
        if session is None:
            raise ToolError(f"Session not found for this account: {session_id}.")
        return prompt_text(
            "session_detail",
            name=session.name,
            objective=session.objective or "à déduire du support",
        )
    if kind in ("sequence", "sessions", "activity"):
        return prompt_text(kind)
    raise ToolError(UNKNOWN_KIND)


def list_chapters():
    """Return every chapter a sequence can be imported into."""
    return [
        {"id": chapter.pk, "name": chapter.name, "matiere": chapter.matiere.name}
        for chapter in Chapter.objects.select_related("matiere").order_by("name", "pk")
    ]


def list_sequences(user):
    """Return the connected designer's sequences."""
    rows = (
        Sequence.objects.filter(creator=user)
        .select_related("chapter")
        .annotate(session_count=Count("sessions"))
        .order_by("name", "pk")
    )
    return [
        {
            "id": row.pk,
            "name": row.name,
            "status": row.status,
            "chapter_id": row.chapter_id,
            "chapter": row.chapter.name,
            "sessions": row.session_count,
        }
        for row in rows
    ]


def get_sequence(user, sequence_id):
    """Return one of the connected designer's sequences and its sessions."""
    sequence = (
        Sequence.objects.filter(creator=user, pk=sequence_id)
        .select_related("chapter")
        .first()
    )
    if sequence is None:
        raise ToolError(f"Sequence not found for this account: {sequence_id}.")
    return {
        "id": sequence.pk,
        "name": sequence.name,
        "status": sequence.status,
        "chapter_id": sequence.chapter_id,
        "chapter": sequence.chapter.name,
        "objectives": sequence.objectives or "",
        "modalities": sequence.modalities or "",
        "tags": sequence.tags,
        "sessions": [
            {
                "id": session.pk,
                "order": session.order,
                "name": session.name,
                "objective": session.objective,
                "session_type": session.session_type,
                "phases": session.phases.count(),
            }
            for session in sequence.sessions.order_by("order", "pk")
        ],
    }


def _validated(kind, plan):
    """Validate one plan and turn a schema failure into a tool error."""
    try:
        return importing.validate_plan(kind, plan)
    except ValidationError as exc:
        raise ToolError(" ".join(exc.messages)) from exc


def import_sequence_plan(user, chapter_id, plan):
    """Create a draft sequence and its sessions from a plan."""
    chapter = Chapter.objects.filter(pk=chapter_id).first()
    if chapter is None:
        raise ToolError(f"Chapter not found: {chapter_id}.")
    _validated("sequence", plan)
    sequence = importing.import_sequence_plan(user, chapter, plan)
    return {
        "id": sequence.pk,
        "name": sequence.name,
        "status": sequence.status,
        "url": reverse("manage_sequence", args=[sequence.pk]),
    }


def import_sequence_full(user, chapter_id, plan):
    """Create a complete draft sequence, its sessions and every activity."""
    chapter = Chapter.objects.filter(pk=chapter_id).first()
    if chapter is None:
        raise ToolError(f"Chapter not found: {chapter_id}.")
    _validated("sequence_full", plan)
    sequence = importing.import_sequence_full_plan(user, chapter, plan)
    return {
        "id": sequence.pk,
        "name": sequence.name,
        "status": sequence.status,
        "sessions": sequence.sessions.count(),
        "url": reverse("manage_sequence", args=[sequence.pk]),
    }


def append_sessions(user, sequence_id, plan):
    """Append sessions from a plan to one of the designer's draft sequences."""
    sequence = Sequence.objects.filter(
        creator=user, status="DRAFT", pk=sequence_id
    ).first()
    if sequence is None:
        raise ToolError(f"Draft sequence not found for this account: {sequence_id}.")
    _validated("sessions", plan)
    sessions = importing.append_sessions(user, sequence, plan)
    return {
        "sequence_id": sequence.pk,
        "sessions": [
            {"id": session.pk, "order": session.order, "name": session.name}
            for session in sessions
        ],
        "url": reverse("manage_sequence", args=[sequence.pk]),
    }


def import_session_detail(user, session_id, plan):
    """Append phases and activities from a plan to a draft session."""
    session = editable_sessions(user).filter(pk=session_id).first()
    if session is None:
        raise ToolError(f"Draft session not found for this account: {session_id}.")
    _validated("session_detail", plan)
    phases = importing.import_session_detail(user, session, plan)
    return {
        "session_id": session.pk,
        "sequence_id": session.sequence_id,
        "phases": len(phases),
        "url": reverse("manage_session", args=[session.pk]),
    }


def build_server(user):
    """Build the read-only MCP server bound to one designer account."""
    require_designer(user)
    server = MCPServer("revisetech", instructions=INSTRUCTIONS, log_level="WARNING")

    @server.tool(name="get_schema")
    def get_schema_tool(kind: str) -> str:
        """Return the JSON schema for one authoring document.

        kind is one of sequence (the complete sequence), sessions,
        session_detail or activity. The JSON the assistant produces must
        validate against this schema.
        """
        return get_schema(kind)

    @server.tool(name="get_prompt")
    def get_prompt_tool(kind: str, session_id: int | None = None) -> str:
        """Return the authoring prompt for one document kind.

        kind is one of sequence (the complete sequence), sessions,
        session_detail or activity. session_detail requires session_id, the id
        of one of the designer's draft sessions, because its prompt names the
        session and its objective.
        """
        return get_prompt(user, kind, session_id)

    @server.tool(name="list_chapters")
    def list_chapters_tool() -> list[dict[str, object]]:
        """List the chapters a sequence can be imported into."""
        return list_chapters()

    @server.tool(name="list_sequences")
    def list_sequences_tool() -> list[dict[str, object]]:
        """List the connected designer's sequences with chapter, status and session count."""
        return list_sequences(user)

    @server.tool(name="get_sequence")
    def get_sequence_tool(sequence_id: int) -> dict[str, object]:
        """Return one of the connected designer's sequences with its sessions.

        Each session carries its order, name, objective, type and phase count.
        """
        return get_sequence(user, sequence_id)

    @server.tool(name="import_sequence_plan")
    def import_sequence_plan_tool(
        chapter_id: int, plan: dict[str, object]
    ) -> dict[str, object]:
        """Validate a sequence plan and create it as a draft under one chapter.

        plan must match the sequence schema. The sequence is created in draft
        for the connected designer; nothing is submitted or published.
        """
        return import_sequence_plan(user, chapter_id, plan)

    @server.tool(name="import_sequence_full")
    def import_sequence_full_tool(
        chapter_id: int, plan: dict[str, object]
    ) -> dict[str, object]:
        """Validate and import a complete sequence in one call.

        plan must match the complete sequence schema: the sequence, all its
        sessions, their phases and activities. Use this tool first so the draft
        is not empty; append_sessions, import_session_detail and the activity
        tools remain available to add forgotten content.
        """
        return import_sequence_full(user, chapter_id, plan)

    @server.tool(name="append_sessions")
    def append_sessions_tool(
        sequence_id: int, plan: dict[str, object]
    ) -> dict[str, object]:
        """Validate a session plan and append its sessions to a draft sequence.

        plan must match the sessions schema; the sequence must belong to the
        connected designer and still be in draft.
        """
        return append_sessions(user, sequence_id, plan)

    @server.tool(name="import_session_detail")
    def import_session_detail_tool(
        session_id: int, plan: dict[str, object]
    ) -> dict[str, object]:
        """Validate a session outline and append its phases to a draft session.

        plan must match the session_detail schema; the session must belong to a
        draft sequence of the connected designer. Activities, questions and
        choices are created as drafts and the sequence is flagged for review.
        """
        return import_session_detail(user, session_id, plan)

    return server
