"""Designer workshop: sequences, sessions, quizzes, activity proposals."""

import json

from django.urls import reverse
from django.utils import timezone

from apps.authoring.models import ActivityProposal
from apps.authoring.prompts import PROMPTS, prompt_text
from apps.classroom.models import ActivitySelection
from apps.classroom.utils import can_student_access_activity
from apps.pedagogy.models import Activity, Sequence, SessionActivity
from apps.testing import RevisetechTestCase

from .helpers import SEQUENCE_PLAN, SESSION_DETAIL_PLAN, SESSION_PLAN


class ProposalTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        sequence, self.session, _ = self.make_published_quiz()
        self.local = Activity.objects.create(
            title="Exercice maison",
            activity_type="EXERCISE",
            is_local=True,
            creator=self.teacher,
            classe=self.classe,
        )
        SessionActivity.objects.create(
            session=self.session,
            activity=self.local,
            is_validated=True,
            validated_by=self.teacher,
            validated_at=timezone.now(),
        )
        self.local.sessions.add(self.session)

    def test_teacher_proposes_own_local_activity(self):
        self.login(self.teacher)
        self.client.post(reverse("propose_activity", args=[self.local.id]))
        proposal = ActivityProposal.objects.get()
        self.assertEqual((proposal.teacher, proposal.status), (self.teacher, "PENDING"))

    def test_same_activity_is_not_proposed_twice(self):
        self.login(self.teacher)
        self.client.post(reverse("propose_activity", args=[self.local.id]))
        self.client.post(reverse("propose_activity", args=[self.local.id]))
        self.assertEqual(ActivityProposal.objects.count(), 1)

    def test_teacher_cannot_propose_someone_elses_activity(self):
        self.login(self.other_teacher)
        self.client.post(reverse("propose_activity", args=[self.local.id]))
        self.assertEqual(ActivityProposal.objects.count(), 0)

    def test_teacher_cannot_accept_a_proposal(self):
        proposal = ActivityProposal.objects.create(activity=self.local, teacher=self.teacher)
        self.login(self.teacher)
        self.client.post(reverse("handle_proposal", args=[proposal.id, "accept"]))
        proposal.refresh_from_db()
        self.assertEqual(proposal.status, "PENDING")

    def test_designer_rejects_a_proposal(self):
        proposal = ActivityProposal.objects.create(activity=self.local, teacher=self.teacher)
        self.login(self.designer)
        self.client.post(reverse("handle_proposal", args=[proposal.id, "reject"]))
        proposal.refresh_from_db()
        self.local.refresh_from_db()
        self.assertEqual(proposal.status, "REJECTED")
        self.assertTrue(self.local.is_local)

    def test_accepting_a_proposal_keeps_the_activity_available_to_its_class(self):
        """Report 2.4: accepting removes the activity from the class that proposed it."""
        proposal = ActivityProposal.objects.create(activity=self.local, teacher=self.teacher)
        self.login(self.designer)
        self.client.post(reverse("handle_proposal", args=[proposal.id, "accept"]))

        self.local.refresh_from_db()
        proposal.refresh_from_db()
        self.assertFalse(self.local.is_local)
        self.assertIsNone(self.local.classe)
        self.assertEqual(proposal.status, "ACCEPTED")
        self.assertTrue(
            ActivitySelection.objects.filter(
                classe=self.classe, activity=self.local, is_used=True
            ).exists()
        )
        self.assertTrue(can_student_access_activity(self.student, self.local))

    def test_student_cannot_propose_an_activity(self):
        self.login(self.student)
        response = self.client.post(reverse("propose_activity", args=[self.local.id]))
        self.assertEqual(response.status_code, 403)
        self.assertFalse(ActivityProposal.objects.exists())

    def test_teacher_cannot_open_the_proposals_page(self):
        self.login(self.teacher)
        response = self.client.get(reverse("designer_proposals"))
        self.assertEqual(response.status_code, 403)

    def test_regulator_treats_proposals_through_the_designer_role(self):
        proposal = ActivityProposal.objects.create(activity=self.local, teacher=self.teacher)
        self.login(self.regulator)
        self.client.post(reverse("handle_proposal", args=[proposal.id, "reject"]))
        proposal.refresh_from_db()
        self.assertEqual(proposal.status, "REJECTED")

    def test_an_already_handled_proposal_is_refused(self):
        proposal = ActivityProposal.objects.create(
            activity=self.local,
            teacher=self.teacher,
            status="REJECTED",
        )
        self.login(self.designer)
        response = self.client.post(
            reverse("handle_proposal", args=[proposal.id, "accept"])
        )
        proposal.refresh_from_db()
        self.assertEqual(response.status_code, 404)
        self.assertEqual(proposal.status, "REJECTED")



class PromptLibraryTests(RevisetechTestCase):
    def test_the_library_lists_every_prompt(self):
        self.login(self.designer)
        response = self.client.get(reverse("prompt_library"))

        self.assertEqual(response.status_code, 200)
        for item in PROMPTS:
            self.assertContains(response, item["title"])

    def test_the_library_offers_each_prompt_schema(self):
        self.login(self.designer)
        response = self.client.get(reverse("prompt_library"))

        for item in PROMPTS:
            with self.subTest(kind=item["key"]):
                url = reverse("prompt_schema", args=[item["key"]])
                self.assertContains(response, f'href="{url}"')

    def test_each_prompt_schema_can_be_downloaded(self):
        self.login(self.designer)
        expected = {
            "sequence": "sequence-full.schema.json",
            "sessions": "session.schema.json",
            "session_detail": "session-detail.schema.json",
            "activity": "activity.schema.json",
        }

        for kind, filename in expected.items():
            with self.subTest(kind=kind):
                response = self.client.get(
                    reverse("prompt_schema", args=[kind])
                )
                self.assertEqual(response.status_code, 200)
                self.assertIn(
                    filename,
                    response["Content-Disposition"],
                )

    def test_an_unknown_schema_is_not_found(self):
        self.login(self.designer)
        response = self.client.get(
            reverse("prompt_schema", args=["unknown"])
        )

        self.assertEqual(response.status_code, 404)

    def test_teachers_cannot_download_a_prompt_schema(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("prompt_schema", args=["sequence"])
        )

        self.assertEqual(response.status_code, 403)

    def test_the_library_is_closed_to_teachers(self):
        self.login(self.teacher)
        self.assertEqual(self.client.get(reverse("prompt_library")).status_code, 403)

    def test_the_sequence_guide_offers_the_library(self):
        self.login(self.designer)
        response = self.client.get(reverse("construction_guide"))

        self.assertContains(response, f'href="{reverse("prompt_library")}"')

    def test_the_sequence_guide_uses_the_library_prompt(self):
        self.login(self.designer)
        response = self.client.get(reverse("construction_guide"))

        self.assertIn(prompt_text("sequence"), response.content.decode())

    def test_the_session_guide_fills_the_prompt_with_the_session(self):
        sequence = self.make_sequence()
        session = self.make_session(sequence, name="Portes logiques")
        session.objective = ""
        session.save(update_fields=["objective"])

        self.login(self.designer)
        response = self.client.get(
            reverse("session_detail_construction_guide", args=[session.id])
        )
        content = response.content.decode()

        self.assertIn("Prépare le déroulé de la séance « Portes logiques »", content)
        self.assertIn("Objectif : à déduire du support", content)

    def test_the_activity_prompt_documents_order_words_and_whiteboard(self):
        self.assertIn("ORDER_WORDS", prompt_text("activity"))
        self.assertIn("WHITEBOARD", prompt_text("activity"))
        self.assertIn("mots dans l’ordre", prompt_text("session_detail"))

    def test_the_activity_prompt_documents_fill_blank(self):
        self.assertIn("FILL_BLANK", prompt_text("activity"))

    def test_the_activity_prompt_documents_position_slots_and_pages(self):
        text = prompt_text("activity")
        self.assertIn("POSITION_SLOTS", text)
        self.assertIn("pages", text)
        self.assertIn("context", text)
        self.assertIn("input_mode", text)
        self.assertIn("notion", text)
        self.assertIn("correction", text)
        self.assertIn("350 à 450", text)
        self.assertIn("list", text)
        self.assertIn("table", text)
        self.assertIn("surlignage", text)
        self.assertIn("retour à la ligne après chaque signe =", text)
        self.assertIn("WRITTEN", text)
        self.assertIn("expected_answer", text)

    def test_the_sequence_prompt_documents_written_questions_and_line_breaks(self):
        text = prompt_text("sequence")
        self.assertIn("WRITTEN", text)
        self.assertIn("expected_answer", text)
        self.assertIn("retour à la ligne après chaque signe =", text)

    def test_the_activity_guide_imports_question_notion_and_correction(self):
        plan = {
            "schema_version": 1,
            "title": "Quiz avec notions",
            "type": "QUIZ",
            "is_challenge": False,
            "questions": [
                {
                    "text": "Combien vaut 101 en décimal ?",
                    "notion": "Conversion binaire → décimal",
                    "correction": "101₂ = 4 + 0 + 1 = 5.",
                    "choices": [
                        {"text": "5", "is_correct": True},
                        {"text": "7", "is_correct": False},
                    ],
                }
            ],
        }
        self.login(self.designer)
        session = self.make_session(
            self.make_sequence(status="DRAFT"), order=1
        )
        response = self.client.post(
            reverse("activity_construction_guide", args=[session.pk]),
            {"activity_json": json.dumps(plan)},
        )

        self.assertEqual(response.status_code, 302)
        question = Activity.objects.get(title="Quiz avec notions").questions.get()
        self.assertEqual(question.notion, "Conversion binaire → décimal")
        self.assertEqual(question.correction, "101₂ = 4 + 0 + 1 = 5.")

    def test_the_sequence_prompt_asks_for_a_complete_sequence(self):
        text = prompt_text("sequence")
        self.assertIn("ne renvoie jamais un plan seul", text)
        self.assertIn("Chaque séance doit comporter au moins une activité", text)
        self.assertIn("POSITION_SLOTS", text)
        self.assertIn("pages", text)
        self.assertIn("sessions", text)



class ActivityGuideTests(RevisetechTestCase):
    ACTIVITY_PLAN = {
        "schema_version": 1,
        "title": "Quiz guide",
        "type": "QUIZ",
        "is_challenge": False,
        "questions": [
            {
                "text": "Combien vaut 101 en décimal ?",
                "choices": [
                    {"text": "5", "is_correct": True},
                    {"text": "7", "is_correct": False},
                ],
            }
        ],
    }

    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(status="DRAFT")
        self.session = self.make_session(
            self.sequence,
            order=1,
            name="Portes logiques",
        )
        self.login(self.designer)

    def test_the_activity_guide_downloads_the_schema(self):
        response = self.client.get(
            reverse("activity_construction_guide", args=[self.session.pk]),
            {"download": "schema"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "activity.schema.json",
            response["Content-Disposition"],
        )

    def test_the_activity_guide_imports_the_activity_and_its_questions(self):
        response = self.client.post(
            reverse("activity_construction_guide", args=[self.session.pk]),
            {"activity_json": json.dumps(self.ACTIVITY_PLAN)},
        )

        activity = Activity.objects.get(title="Quiz guide")
        self.assertRedirects(
            response,
            reverse("edit_activity", args=[activity.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(activity.creator, self.designer)
        self.assertEqual(activity.activity_type, "QUIZ")
        self.assertEqual(list(activity.sessions.all()), [self.session])
        self.assertEqual(activity.questions.count(), 1)
        self.assertEqual(
            list(
                activity.questions.get().choices.values_list(
                    "text", "is_correct"
                )
            ),
            [("5", True), ("7", False)],
        )
        self.sequence.refresh_from_db()
        self.assertTrue(self.sequence.has_unreviewed_changes)

    def test_the_activity_guide_imports_order_words_questions(self):
        plan = {
            "schema_version": 1,
            "title": "Phrase à remettre",
            "type": "QUIZ",
            "is_challenge": False,
            "questions": [
                {
                    "text": "Remets la phrase dans l'ordre.",
                    "question_type": "ORDER_WORDS",
                    "words": ["le", "chat", "dort"],
                }
            ],
        }
        response = self.client.post(
            reverse("activity_construction_guide", args=[self.session.pk]),
            {"activity_json": json.dumps(plan)},
        )

        self.assertEqual(response.status_code, 302)
        activity = Activity.objects.get(title="Phrase à remettre")
        question = activity.questions.get()
        self.assertEqual(question.question_type, "ORDER_WORDS")
        self.assertEqual(question.payload, {"words": ["le", "chat", "dort"]})

    def test_the_activity_guide_imports_fill_blank_questions(self):
        plan = {
            "schema_version": 1,
            "title": "Phrase à trous",
            "type": "QUIZ",
            "is_challenge": False,
            "questions": [
                {
                    "text": "Le ___ dort.",
                    "question_type": "FILL_BLANK",
                    "answers": ["chat"],
                }
            ],
        }
        response = self.client.post(
            reverse("activity_construction_guide", args=[self.session.pk]),
            {"activity_json": json.dumps(plan)},
        )

        self.assertEqual(response.status_code, 302)
        activity = Activity.objects.get(title="Phrase à trous")
        question = activity.questions.get()
        self.assertEqual(question.question_type, "FILL_BLANK")
        self.assertEqual(question.payload, {"answers": ["chat"]})

    def test_the_activity_guide_imports_written_questions(self):
        plan = {
            "schema_version": 1,
            "title": "Question écrite",
            "type": "EXERCISE",
            "is_challenge": False,
            "content": "Explique la conversion.",
            "questions": [
                {
                    "text": "Explique pourquoi 13 = 1101 en binaire.",
                    "question_type": "WRITTEN",
                    "expected_answer": "13 = 8 + 4 + 1.",
                    "keywords": "poids, somme",
                    "notion": "Décomposition en puissances de 2",
                    "correction": "On décompose 13 en somme de puissances de 2.",
                }
            ],
        }
        response = self.client.post(
            reverse("activity_construction_guide", args=[self.session.pk]),
            {"activity_json": json.dumps(plan)},
        )

        self.assertEqual(response.status_code, 302)
        question = Activity.objects.get(title="Question écrite").questions.get()
        self.assertEqual(question.question_type, "WRITTEN")
        self.assertEqual(question.expected_answer, "13 = 8 + 4 + 1.")
        self.assertEqual(question.keywords, "poids, somme")

    def test_the_activity_guide_imports_a_whiteboard_activity(self):
        plan = {
            "schema_version": 1,
            "title": "Tableau de schéma",
            "type": "WHITEBOARD",
            "is_challenge": False,
            "content": "Dessine le schéma fonctionnel.",
        }
        response = self.client.post(
            reverse("activity_construction_guide", args=[self.session.pk]),
            {"activity_json": json.dumps(plan)},
        )

        self.assertEqual(response.status_code, 302)
        activity = Activity.objects.get(title="Tableau de schéma")
        self.assertEqual(activity.activity_type, "WHITEBOARD")
        self.assertEqual(activity.content, "Dessine le schéma fonctionnel.")
        self.assertFalse(activity.questions.exists())

    def test_the_activity_generation_page_links_to_the_guide(self):
        response = self.client.get(
            reverse("activity_generation", args=[self.session.pk])
        )

        self.assertContains(
            response,
            reverse("activity_construction_guide", args=[self.session.pk]),
        )
        self.assertContains(response, "Méthode avancée")

    def test_a_validated_sequence_is_not_reachable(self):
        sequence = self.make_sequence(status="VALIDATED")
        session = self.make_session(sequence, order=1)
        response = self.client.get(
            reverse("activity_construction_guide", args=[session.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_teachers_cannot_open_the_activity_guide(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("activity_construction_guide", args=[self.session.pk])
        )

        self.assertEqual(response.status_code, 403)



class ImportGuideTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.designer)

    def test_the_sequence_guide_still_creates_a_draft(self):
        response = self.client.post(
            reverse("construction_guide"),
            {"chapter": self.chapter.pk, "sequence_json": json.dumps(SEQUENCE_PLAN)},
        )

        sequence = Sequence.objects.get(creator=self.designer)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("manage_sequence", args=[sequence.pk]))
        self.assertEqual(sequence.status, "DRAFT")
        self.assertEqual(sequence.sessions.count(), 2)

    def test_the_sequence_guide_imports_the_complete_sequence(self):
        plan = {
            "schema_version": 1,
            "sequence": {"name": "Numération complète"},
            "sessions": [
                {
                    "name": "Séance 1",
                    "phases": [
                        {
                            "name": "Cours",
                            "instructions": "Lire la page.",
                            "activity": {
                                "type": "COURSE",
                                "title": "Les bases",
                                "pages": [
                                    {
                                        "title": "Page 1",
                                        "blocks": [
                                            {
                                                "type": "paragraph",
                                                "text": "En base 2, on compte avec **0** et **1**.",
                                            }
                                        ],
                                    }
                                ],
                            },
                        }
                    ],
                }
            ],
        }
        response = self.client.post(
            reverse("construction_guide"),
            {"chapter": self.chapter.pk, "sequence_json": json.dumps(plan)},
        )

        sequence = Sequence.objects.get(creator=self.designer)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(sequence.sessions.count(), 1)
        session = sequence.sessions.get()
        self.assertEqual(session.phases.count(), 1)
        activity = session.phases.get().activity
        self.assertEqual(activity.title, "Les bases")
        self.assertEqual(activity.pages[0]["title"], "Page 1")

    def test_the_session_guide_still_appends_sessions(self):
        sequence = self.make_sequence()

        response = self.client.post(
            reverse("session_construction_guide", args=[sequence.pk]),
            {"sessions_json": json.dumps(SESSION_PLAN)},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("manage_sequence", args=[sequence.pk]))
        self.assertEqual(
            list(sequence.sessions.values_list("name", flat=True)), ["Séance ajoutée"]
        )

    def test_the_session_detail_guide_still_appends_phases(self):
        sequence = self.make_sequence()
        session = self.make_session(sequence, order=1)

        response = self.client.post(
            reverse("session_detail_construction_guide", args=[session.pk]),
            {"session_detail_json": json.dumps(SESSION_DETAIL_PLAN)},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("manage_session", args=[session.pk]))
        self.assertEqual(session.phases.count(), 2)

    def test_the_session_detail_guide_imports_order_words_questions(self):
        sequence = self.make_sequence()
        session = self.make_session(sequence, order=1)
        plan = {
            "schema_version": 1,
            "phases": [
                {
                    "name": "Pratique",
                    "instructions": "Remettre la phrase dans l'ordre.",
                    "activity": {
                        "type": "QUIZ",
                        "title": "Phrase",
                        "questions": [
                            {
                                "text": "Remets la phrase dans l'ordre.",
                                "question_type": "ORDER_WORDS",
                                "words": ["le", "chat", "dort"],
                            }
                        ],
                    },
                }
            ],
        }

        response = self.client.post(
            reverse("session_detail_construction_guide", args=[session.pk]),
            {"session_detail_json": json.dumps(plan)},
        )

        self.assertEqual(response.status_code, 302)
        question = session.phases.get().activity.questions.get()
        self.assertEqual(question.question_type, "ORDER_WORDS")
        self.assertEqual(question.payload, {"words": ["le", "chat", "dort"]})

