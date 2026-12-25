"""Designer workshop: sequences, sessions, quizzes, activity proposals."""

import asyncio
import os
import sys
from io import StringIO
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase
from django.urls import reverse
from mcp import Client, StdioServerParameters
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from apps.authoring import mcp_server
from apps.authoring.prompts import prompt_text
from apps.pedagogy.models import Sequence, Session
from apps.testing import RevisetechTestCase

from .helpers import SEQUENCE_PLAN, SESSION_DETAIL_PLAN, SESSION_PLAN


class McpToolTests(RevisetechTestCase):
    def test_schema_tools_return_the_published_files(self):
        for kind in ("sequence", "sessions", "session_detail", "activity"):
            with self.subTest(kind=kind):
                expected = (mcp_server.SCHEMA_DIR / mcp_server.SCHEMAS[kind]).read_text(
                    encoding="utf-8"
                )
                self.assertEqual(mcp_server.get_schema(kind), expected)

    def test_an_unknown_kind_is_refused(self):
        with self.assertRaises(ToolError):
            mcp_server.get_schema("quiz")
        with self.assertRaises(ToolError):
            mcp_server.get_prompt(self.designer, "quiz")

    def test_prompts_come_from_the_library(self):
        self.assertEqual(
            mcp_server.get_prompt(self.designer, "sequence"), prompt_text("sequence")
        )
        self.assertEqual(mcp_server.get_prompt(self.designer, "sessions"), prompt_text("sessions"))
        self.assertEqual(
            mcp_server.get_prompt(self.designer, "activity"), prompt_text("activity")
        )

    def test_the_session_detail_prompt_is_filled_from_a_draft_session(self):
        sequence = self.make_sequence()
        session = self.make_session(sequence, order=1, name="Séance binaire")
        Session.objects.filter(pk=session.pk).update(objective="")

        text = mcp_server.get_prompt(self.designer, "session_detail", session_id=session.pk)

        self.assertIn("« Séance binaire »", text)
        self.assertIn("à déduire du support", text)

    def test_a_validated_session_has_no_detail_prompt(self):
        sequence = self.make_sequence(status="VALIDATED")
        session = self.make_session(sequence, order=1)

        with self.assertRaises(ToolError):
            mcp_server.get_prompt(self.designer, "session_detail", session_id=session.pk)

    def test_the_session_detail_prompt_needs_a_session(self):
        with self.assertRaises(ToolError):
            mcp_server.get_prompt(self.designer, "session_detail")

    def test_chapters_come_with_their_subject(self):
        self.assertEqual(
            mcp_server.list_chapters(),
            [{"id": self.chapter.pk, "name": "Chapitre 1", "matiere": "Mathématiques"}],
        )

    def test_the_sequence_list_is_scoped_to_the_connected_designer(self):
        own = self.make_sequence(name="Ma séquence")
        self.make_session(own, order=1)
        self.make_sequence(name="Celle de l'autre", creator=self.other_designer)

        rows = mcp_server.list_sequences(self.designer)

        self.assertEqual([row["id"] for row in rows], [own.pk])
        self.assertEqual(rows[0]["chapter_id"], self.chapter.pk)
        self.assertEqual(rows[0]["sessions"], 1)

    def test_get_sequence_returns_the_sessions_and_their_phase_count(self):
        sequence = self.make_sequence(name="Séquence lue")
        session = self.make_session(sequence, order=1, name="Séance 1")

        data = mcp_server.get_sequence(self.designer, sequence.pk)

        self.assertEqual(data["name"], "Séquence lue")
        self.assertEqual(data["sessions"][0]["id"], session.pk)
        self.assertEqual(data["sessions"][0]["phases"], 0)

    def test_a_designer_cannot_read_someone_elses_sequence(self):
        foreign = self.make_sequence(name="Étrangère", creator=self.other_designer)

        with self.assertRaises(ToolError):
            mcp_server.get_sequence(self.designer, foreign.pk)

    def test_only_a_designer_account_builds_the_server(self):
        with self.assertRaises(ToolError):
            mcp_server.build_server(self.teacher)

        self.assertIsInstance(mcp_server.build_server(self.designer), MCPServer)

    def test_the_server_exposes_the_read_and_write_tools(self):
        server = mcp_server.build_server(self.designer)

        async def names():
            async with Client(server) as client:
                result = await client.list_tools()
                return sorted(tool.name for tool in result.tools)

        self.assertEqual(
            asyncio.run(names()),
            [
                "append_sessions",
                "get_prompt",
                "get_schema",
                "get_sequence",
                "import_sequence_full",
                "import_sequence_plan",
                "import_session_detail",
                "list_chapters",
                "list_sequences",
            ],
        )



class McpCommandTests(RevisetechTestCase):
    def test_the_command_starts_the_stdio_server_for_a_designer(self):
        out = StringIO()
        with patch.object(MCPServer, "run") as run:
            call_command("mcp", user="design", stdout=out)

        run.assert_called_once_with(transport="stdio")
        self.assertEqual(out.getvalue(), "")

    def test_the_command_reads_the_account_from_mcp_user(self):
        with patch.dict(os.environ, {"MCP_USER": "design"}):
            with patch.object(MCPServer, "run") as run:
                call_command("mcp")

        run.assert_called_once_with(transport="stdio")

    def test_the_command_refuses_a_missing_account(self):
        with patch.dict(os.environ, {"MCP_USER": ""}):
            with self.assertRaises(CommandError):
                call_command("mcp")

    def test_the_command_refuses_an_unknown_account(self):
        with self.assertRaises(CommandError):
            call_command("mcp", user="inconnu")

    def test_the_command_refuses_an_account_without_the_designer_role(self):
        with self.assertRaises(CommandError):
            call_command("mcp", user="teach")



class McpTransportTests(SimpleTestCase):
    SNIPPET = """
import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_test")
django.setup()

from apps.authoring import mcp_server


class Groups:
    def values_list(self, *args, **kwargs):
        return ["Concepteur"]


class FakeUser:
    pk = 1
    username = "Concepteur1"
    is_authenticated = True
    groups = Groups()


mcp_server.build_server(FakeUser()).run(transport="stdio")
"""

    def test_the_stdio_server_answers_the_protocol_on_stdout(self):
        params = StdioServerParameters(
            command=sys.executable,
            args=["-c", self.SNIPPET],
            cwd=str(settings.BASE_DIR),
            env={**os.environ, "DJANGO_SETTINGS_MODULE": "config.settings_test"},
        )

        async def names():
            async with Client(params) as client:
                result = await client.list_tools()
                return sorted(tool.name for tool in result.tools)

        self.assertEqual(
            asyncio.run(names()),
            [
                "append_sessions",
                "get_prompt",
                "get_schema",
                "get_sequence",
                "import_sequence_full",
                "import_sequence_plan",
                "import_session_detail",
                "list_chapters",
                "list_sequences",
            ],
        )



class McpImportToolTests(RevisetechTestCase):
    def test_a_sequence_plan_is_created_as_a_draft_for_the_designer(self):
        result = mcp_server.import_sequence_plan(
            self.designer, self.chapter.pk, SEQUENCE_PLAN
        )

        sequence = Sequence.objects.get(pk=result["id"])
        self.assertEqual(sequence.status, "DRAFT")
        self.assertEqual(sequence.creator, self.designer)
        self.assertEqual(sequence.chapter, self.chapter)
        self.assertEqual(sequence.objectives, "Compter en binaire.")
        self.assertEqual(
            list(sequence.sessions.values_list("order", "name", "session_type")),
            [
                (1, "Découverte", "COURSE"),
                (2, "Travaux pratiques", "TP"),
            ],
        )
        self.assertEqual(result["status"], "DRAFT")
        self.assertEqual(result["url"], reverse("manage_sequence", args=[sequence.pk]))

    def test_a_sequence_plan_outside_the_schema_is_refused(self):
        plan = {"schema_version": 1, "planned_sessions": [{"name": "Sans titre"}]}

        with self.assertRaises(ToolError):
            mcp_server.import_sequence_plan(self.designer, self.chapter.pk, plan)

        self.assertFalse(Sequence.objects.exists())

    def test_a_complete_sequence_is_imported_with_its_sessions_and_activities(self):
        plan = {
            "schema_version": 1,
            "sequence": {"name": "Séquence complète"},
            "sessions": [
                {
                    "name": "Séance 1",
                    "phases": [
                        {
                            "name": "Quiz",
                            "instructions": "Répondre.",
                            "activity": {
                                "type": "QUIZ",
                                "title": "Quiz binaire",
                                "questions": [
                                    {
                                        "text": "Combien vaut 10 ?",
                                        "choices": [
                                            {"text": "2", "is_correct": True},
                                            {"text": "1", "is_correct": False},
                                        ],
                                    }
                                ],
                            },
                        }
                    ],
                }
            ],
        }

        result = mcp_server.import_sequence_full(
            self.designer, self.chapter.pk, plan
        )

        sequence = Sequence.objects.get(pk=result["id"])
        self.assertEqual(result["sessions"], 1)
        session = sequence.sessions.get()
        self.assertEqual(session.phases.count(), 1)
        self.assertEqual(session.phases.get().activity.title, "Quiz binaire")

    def test_a_complete_sequence_without_activity_is_refused(self):
        plan = {
            "schema_version": 1,
            "sequence": {"name": "Séquence vide"},
            "sessions": [
                {
                    "name": "Séance vide",
                    "phases": [
                        {"name": "Cours", "instructions": "Écouter."}
                    ],
                }
            ],
        }

        with self.assertRaises(ToolError):
            mcp_server.import_sequence_full(self.designer, self.chapter.pk, plan)

        self.assertFalse(Sequence.objects.exists())

    def test_an_unknown_chapter_is_refused(self):
        with self.assertRaises(ToolError):
            mcp_server.import_sequence_plan(self.designer, 9999, SEQUENCE_PLAN)

        self.assertFalse(Sequence.objects.exists())

    def test_sessions_are_appended_to_a_draft_sequence_and_flag_it(self):
        sequence = self.make_sequence()
        self.make_session(sequence, order=1, name="Existante")

        result = mcp_server.append_sessions(self.designer, sequence.pk, SESSION_PLAN)

        sequence.refresh_from_db()
        self.assertTrue(sequence.has_unreviewed_changes)
        self.assertEqual(
            list(sequence.sessions.values_list("order", "name", "session_type")),
            [
                (1, "Existante", "COURSE"),
                (2, "Séance ajoutée", "TD"),
            ],
        )
        self.assertEqual(result["sessions"][0]["order"], 2)
        self.assertEqual(result["url"], reverse("manage_sequence", args=[sequence.pk]))

    def test_sessions_are_refused_on_a_validated_sequence(self):
        sequence = self.make_sequence(status="VALIDATED")

        with self.assertRaises(ToolError):
            mcp_server.append_sessions(self.designer, sequence.pk, SESSION_PLAN)

        self.assertFalse(sequence.sessions.exists())

    def test_sessions_are_refused_on_someone_elses_sequence(self):
        foreign = self.make_sequence(creator=self.other_designer)

        with self.assertRaises(ToolError):
            mcp_server.append_sessions(self.designer, foreign.pk, SESSION_PLAN)

        self.assertFalse(foreign.sessions.exists())

    def test_a_session_outline_adds_phases_activity_and_flags_the_sequence(self):
        sequence = self.make_sequence()
        session = self.make_session(sequence, order=1, name="Séance")

        result = mcp_server.import_session_detail(
            self.designer, session.pk, SESSION_DETAIL_PLAN
        )

        sequence.refresh_from_db()
        self.assertTrue(sequence.has_unreviewed_changes)
        self.assertEqual(result["phases"], 2)
        self.assertEqual(
            list(session.phases.values_list("order", "name")),
            [(1, "Mise en situation"), (2, "Exercice")],
        )
        activity = session.phases.get(order=2).activity
        self.assertEqual(activity.title, "Conversion")
        self.assertEqual(activity.creator, self.designer)
        self.assertTrue(activity.sessions.filter(pk=session.pk).exists())

    def test_a_session_outline_outside_the_schema_is_refused(self):
        sequence = self.make_sequence()
        session = self.make_session(sequence, order=1)

        with self.assertRaises(ToolError):
            mcp_server.import_session_detail(
                self.designer, session.pk, {"schema_version": 1, "phases": []}
            )

        self.assertFalse(session.phases.exists())
        sequence.refresh_from_db()
        self.assertFalse(sequence.has_unreviewed_changes)

    def test_a_session_outline_is_refused_on_a_validated_sequence(self):
        sequence = self.make_sequence(status="VALIDATED")
        session = self.make_session(sequence, order=1)

        with self.assertRaises(ToolError):
            mcp_server.import_session_detail(
                self.designer, session.pk, SESSION_DETAIL_PLAN
            )

        self.assertFalse(session.phases.exists())

    def test_a_session_outline_is_refused_on_someone_elses_session(self):
        foreign = self.make_sequence(creator=self.other_designer)
        session = self.make_session(foreign, order=1)

        with self.assertRaises(ToolError):
            mcp_server.import_session_detail(
                self.designer, session.pk, SESSION_DETAIL_PLAN
            )

        self.assertFalse(session.phases.exists())

    def test_the_server_exposes_the_import_tool_schemas(self):
        server = mcp_server.build_server(self.designer)

        async def parameters():
            async with Client(server) as client:
                result = await client.list_tools()
                return {
                    tool.name: tool.input_schema
                    for tool in result.tools
                    if tool.name
                    in {
                        "import_sequence_plan",
                        "append_sessions",
                        "import_session_detail",
                    }
                }

        schemas = asyncio.run(parameters())

        self.assertEqual(len(schemas), 3)
        self.assertIn("plan", schemas["import_sequence_plan"]["properties"])

