"""Atelier du concepteur : séquences, séances, quiz, propositions d'activités."""

import asyncio
import json
import os
import sys
import tempfile
import zipfile
from io import BytesIO, StringIO
from unittest.mock import patch

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from mcp import Client, StdioServerParameters
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from ai_services.services import GENERATION_MAX_TOKENS, GenerationError
from apps.authoring import mcp_server
from apps.authoring.documents import read_editable_document
from apps.authoring.forms import ActivityForm
from apps.authoring.generation import generate_document
from apps.authoring.models import ActivityProposal
from apps.authoring.prompts import PROMPTS, prompt_text
from apps.classroom.models import ActivitySelection
from apps.classroom.utils import can_student_access_activity
from apps.pedagogy.models import Activity, Choice, Question, Sequence, Session, SessionActivity
from apps.pedagogy.services import clone_activity
from apps.testing import RevisetechTestCase

INTENTION = {
    "tags": "binaire, logique",
    "objectives": "Convertir un nombre du décimal vers le binaire.",
    "modalities": "Deux séances en début d'année.",
    "credits": "1",
    "points": "100",
    "challenge_level3_points": "3",
    # Formulaires des séances prévisionnelles : aucun ici
    "planned_sessions-TOTAL_FORMS": "0",
    "planned_sessions-INITIAL_FORMS": "0",
}


class SequenceTests(RevisetechTestCase):
    def test_designer_creates_a_draft_sequence(self):
        self.login(self.designer)
        self.client.post(
            reverse("designer_dashboard"), {"name": "Codage", "chapter": self.chapter.id}
        )
        sequence = Sequence.objects.get(name="Codage")
        self.assertEqual(sequence.creator, self.designer)
        self.assertEqual(sequence.status, "EN_COURS")

    def test_designer_cannot_open_someone_elses_sequence(self):
        sequence = self.make_sequence(creator=self.other_designer)
        self.login(self.designer)
        response = self.client.get(reverse("manage_sequence", args=[sequence.id]))
        self.assertEqual(response.status_code, 404)

    def test_saving_the_intention_keeps_the_draft_status(self):
        sequence = self.make_sequence()
        self.login(self.designer)
        self.client.post(
            reverse("manage_sequence", args=[sequence.id]), {**INTENTION, "save_intention": "1"}
        )
        sequence.refresh_from_db()
        self.assertEqual(sequence.status, "EN_COURS")
        self.assertEqual(sequence.tags, "binaire, logique")

    def test_the_new_session_modal_announces_no_notification(self):
        sequence = self.make_sequence()
        self.login(self.designer)
        response = self.client.get(reverse("manage_sequence", args=[sequence.id]))
        self.assertContains(response, "Nouvelle séance")
        self.assertNotContains(response, "sera notifié au régulateur")

    def test_a_draft_sequence_links_to_its_prompt_guide(self):
        sequence = self.make_sequence()
        self.login(self.designer)
        response = self.client.get(reverse("manage_sequence", args=[sequence.id]))
        self.assertContains(
            response,
            f'href="{reverse("session_construction_guide", args=[sequence.id])}"',
        )

    def test_a_submitted_sequence_hides_the_prompt_guide(self):
        sequence = self.make_sequence(status="SOUMISE")
        self.login(self.designer)
        response = self.client.get(reverse("manage_sequence", args=[sequence.id]))
        self.assertNotContains(
            response,
            reverse("session_construction_guide", args=[sequence.id]),
        )

    def test_draft_sequence_can_be_deleted(self):
        sequence = self.make_sequence()
        self.login(self.designer)
        self.client.post(reverse("delete_sequence", args=[sequence.id]))
        self.assertFalse(Sequence.objects.filter(id=sequence.id).exists())

    def test_sequence_under_review_cannot_be_deleted(self):
        sequence = self.make_sequence(status="SOUMISE")
        self.login(self.designer)
        self.client.post(reverse("delete_sequence", args=[sequence.id]))
        self.assertTrue(Sequence.objects.filter(id=sequence.id).exists())


class SessionTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(status="EN_COURS")
        self.first = self.make_session(self.sequence, order=1)
        self.second = self.make_session(self.sequence, order=2)
        self.third = self.make_session(self.sequence, order=3)
        self.login(self.designer)

    def test_adding_a_session_takes_the_next_number_and_flags_the_sequence(self):
        self.client.post(
            reverse("manage_sequence", args=[self.sequence.id]),
            {"add_session": "1", "name": "Bilan", "objective": ""},
        )
        self.assertEqual(Session.objects.get(name="Bilan").order, 4)
        self.sequence.refresh_from_db()
        self.assertTrue(self.sequence.has_unreviewed_changes)

    def test_deleting_a_session_renumbers_the_others(self):
        self.client.post(reverse("delete_session", args=[self.first.id]))
        orders = list(self.sequence.sessions.values_list("name", "order"))
        self.assertEqual(orders, [("Séance 2", 1), ("Séance 3", 2)])

    def test_validated_session_cannot_be_deleted(self):
        self.first.is_validated = True
        self.first.save()
        self.client.post(reverse("delete_session", args=[self.first.id]))
        self.assertTrue(Session.objects.filter(id=self.first.id).exists())

    def test_the_sequence_page_shows_sessions_as_editable_cards(self):
        response = self.client.get(
            reverse("manage_sequence", args=[self.sequence.id])
        )

        self.assertContains(response, "session-grid")
        self.assertContains(response, "stretched-link")       
        self.assertNotContains(response, "<table")
        self.assertContains(response, "Séance 1")
        self.assertContains(response, 'name="session_ids"')
        self.assertContains(response, reverse("edit_session", args=[self.first.id]))
        self.assertContains(response, reverse("manage_session", args=[self.first.id]))

    def test_other_designer_cannot_delete_a_session(self):
        self.login(self.other_designer)
        response = self.client.post(reverse("delete_session", args=[self.first.id]))
        self.assertEqual(response.status_code, 404)

    def test_moving_a_session_swaps_it_with_its_neighbour(self):
        """Rapport 3.2 : l'échange des numéros enfreint la contrainte d'unicité."""
        self.client.post(reverse("move_session", args=[self.second.id, "up"]))
        self.first.refresh_from_db()
        self.second.refresh_from_db()
        self.assertEqual((self.second.order, self.first.order), (1, 2))

    def test_session_edit_stores_movement_and_postponement_flags(self):
        url = reverse("edit_session", args=[self.first.id])

        self.client.post(url, {"name": self.first.name, "objective": ""})
        self.first.refresh_from_db()
        self.assertFalse(self.first.is_movable)
        self.assertFalse(self.first.is_postponable)

        self.client.post(
            url,
            {
                "name": self.first.name,
                "objective": "",
                "is_movable": "on",
                "is_postponable": "on",
            },
        )
        self.first.refresh_from_db()
        self.assertTrue(self.first.is_movable)
        self.assertTrue(self.first.is_postponable)

    def test_the_new_session_modal_puts_the_two_switches_on_one_row(self):
        response = self.client.get(
            reverse("manage_sequence", args=[self.sequence.id])
        )

        self.assertContains(response, 'class="row g-2 mb-3"')
        self.assertContains(response, 'id="id_is_movable"')
        self.assertContains(response, 'id="id_is_postponable"')
        self.assertContains(response, "Séance déplaçable")
        self.assertContains(response, "Séance reportable")


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix="revisetech-tests-"))
class ActivityAndQuizTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(status="EN_COURS")
        self.session = self.make_session(self.sequence)
        self.login(self.designer)

    def test_designer_adds_an_activity_to_a_session(self):
        self.client.post(
            reverse("manage_session", args=[self.session.id]),
            {"title": "Cours sur le binaire", "activity_type": "COURSE", "content": "…"},
        )
        activity = Activity.objects.get(title="Cours sur le binaire")
        self.assertEqual(list(activity.sessions.all()), [self.session])
        self.assertEqual(activity.creator, self.designer)

    def test_the_session_page_shows_activities_as_clickable_cards(self):
        quiz = self.make_quiz(self.session, title="Quiz de la séance")
        course = Activity.objects.create(
            title="Cours sur le binaire", activity_type="COURSE"
        )
        course.sessions.add(self.session)

        response = self.client.get(
            reverse("manage_session", args=[self.sequence.id, self.session.id])
        )

        self.assertContains(response, "activity-grid")
        self.assertContains(response, "stretched-link")
        self.assertContains(response, reverse("edit_activity", args=[course.id]))
        self.assertContains(response, reverse("edit_activity", args=[quiz.id]))
        self.assertContains(
            response, reverse("manage_quiz_questions", args=[quiz.id])
        )

    def test_designer_adds_a_question_with_its_choices(self):
        quiz = self.make_quiz(self.session, questions=0)
        self.client.post(
            reverse("manage_quiz_questions", args=[quiz.id]),
            {
                "text": "Combien vaut 101 en binaire ?",
                "order": 1,
                "choice_1": "5",
                "choice_2": "3",
                "choice_3": "",
                "choice_4": "",
                "correct_choice": "1",
            },
        )
        question = quiz.questions.get()
        self.assertEqual(question.choices.count(), 2)
        self.assertEqual(question.choices.get(is_correct=True).text, "5")

    def test_designer_adds_a_written_question_without_choices(self):
        exercise = Activity.objects.create(
            title="Exercice écrit", activity_type="EXERCISE"
        )
        exercise.sessions.add(self.session)

        self.client.post(
            reverse("manage_quiz_questions", args=[exercise.id]),
            {
                "text": "Que fait une porte ET ?",
                "order": 1,
                "question_type": "WRITTEN",
                "expected_answer": "Sa sortie vaut 1 si les deux entrées valent 1.",
                "keywords": "ET, sortie",
            },
        )

        question = exercise.questions.get()
        self.assertEqual(question.question_type, "WRITTEN")
        self.assertEqual(question.choices.count(), 0)
        self.assertEqual(question.keywords, "ET, sortie")

    def test_designer_adds_an_order_words_question(self):
        exercise = Activity.objects.create(
            title="Phrase à remettre",
            activity_type="EXERCISE",
        )
        exercise.sessions.add(self.session)

        response = self.client.post(
            reverse("manage_quiz_questions", args=[exercise.id]),
            {
                "text": "Remets la phrase dans l'ordre.",
                "order": 1,
                "question_type": "ORDER_WORDS",
                "order_words": "le, chat, dort",
            },
        )

        self.assertEqual(response.status_code, 302)
        question = exercise.questions.get()
        self.assertEqual(question.question_type, "ORDER_WORDS")
        self.assertEqual(
            question.payload,
            {"words": ["le", "chat", "dort"]},
        )

    def test_order_words_needs_at_least_two_words(self):
        exercise = Activity.objects.create(
            title="Phrase incomplète",
            activity_type="EXERCISE",
        )
        exercise.sessions.add(self.session)

        response = self.client.post(
            reverse("manage_quiz_questions", args=[exercise.id]),
            {
                "text": "Remets la phrase dans l'ordre.",
                "order": 1,
                "question_type": "ORDER_WORDS",
                "order_words": "seul",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(exercise.questions.exists())

    def test_designer_adds_a_fill_blank_question(self):
        exercise = Activity.objects.create(
            title="Texte à compléter",
            activity_type="EXERCISE",
        )
        exercise.sessions.add(self.session)

        response = self.client.post(
            reverse("manage_quiz_questions", args=[exercise.id]),
            {
                "text": "Le ___ dort sur le ___.",
                "order": 1,
                "question_type": "FILL_BLANK",
                "fill_answers": "chat | canapé",
            },
        )

        self.assertEqual(response.status_code, 302)
        question = exercise.questions.get()
        self.assertEqual(question.question_type, "FILL_BLANK")
        self.assertEqual(
            question.payload,
            {"answers": ["chat", "canapé"]},
        )

    def test_fill_blank_needs_one_answer_per_hole(self):
        exercise = Activity.objects.create(
            title="Trous incohérents",
            activity_type="EXERCISE",
        )
        exercise.sessions.add(self.session)

        response = self.client.post(
            reverse("manage_quiz_questions", args=[exercise.id]),
            {
                "text": "Le ___ dort sur le ___.",
                "order": 1,
                "question_type": "FILL_BLANK",
                "fill_answers": "chat",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(exercise.questions.exists())

    def test_designer_adds_a_question_to_a_quiz(self):
        quiz = Activity.objects.create(
            title="Quiz de fin de séquence",
            activity_type="QUIZ",
        )
        quiz.sessions.add(self.session)

        response = self.client.post(
            reverse("manage_quiz_questions", args=[quiz.id]),
            {
                "text": "Que vaut 101 en binaire ?",
                "order": 1,
                "choice_1": "5",
                "choice_2": "3",
                "choice_3": "",
                "choice_4": "",
                "correct_choice": "1",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(quiz.questions.count(), 1)

    def test_a_choice_question_needs_its_correct_choice(self):
        quiz = self.make_quiz(self.session, questions=0)

        self.client.post(
            reverse("manage_quiz_questions", args=[quiz.id]),
            {
                "text": "Question sans bonne réponse",
                "order": 1,
                "question_type": "CHOICE",
                "choice_1": "a",
            },
        )

        self.assertFalse(quiz.questions.exists())

    def test_other_designer_cannot_edit_the_quiz(self):
        quiz = self.make_quiz(self.session)
        self.login(self.other_designer)
        response = self.client.get(reverse("manage_quiz_questions", args=[quiz.id]))
        self.assertEqual(response.status_code, 404)

    def test_designer_deletes_a_question(self):
        quiz = self.make_quiz(self.session, questions=2)
        self.client.post(reverse("delete_question", args=[quiz.questions.first().id]))
        self.assertEqual(quiz.questions.count(), 1)

    def test_html_file_upload_is_refused(self):
        """Rapport 2.6 : le type des fichiers envoyés n'est pas contrôlé."""
        page = SimpleUploadedFile(
            "piege.html", b"<script>alert(1)</script>", content_type="text/html"
        )
        self.client.post(
            reverse("manage_session", args=[self.session.id]),
            {"title": "Fichier piégé", "activity_type": "COURSE", "file_upload": page},
        )
        self.assertFalse(Activity.objects.filter(title="Fichier piégé").exists())

    def test_a_pdf_file_is_accepted(self):
        """Un fichier de la liste fermée passe la validation."""
        form = ActivityForm(
            data={"title": "Cours en PDF", "activity_type": "COURSE"},
            files={
                "file_upload": SimpleUploadedFile(
                    "cours.pdf", b"%PDF-1.4", content_type="application/pdf"
                )
            },
        )

        self.assertTrue(form.is_valid())

    def test_audio_video_and_package_files_are_accepted(self):
        for filename in (
            "podcast.mp3",
            "capsule.mp4",
            "animation.scorm",
            "exercice.h5p",
        ):
            with self.subTest(filename=filename):
                form = ActivityForm(
                    data={"title": "Média", "activity_type": "COURSE"},
                    files={
                        "file_upload": SimpleUploadedFile(filename, b"data")
                    },
                )
                self.assertTrue(form.is_valid(), form.errors)

    def test_editing_an_activity_of_a_validated_sequence_is_refused(self):
        sequence, session, quiz = self.make_published_quiz()
        get_response = self.client.get(reverse("edit_activity", args=[quiz.id]))
        response = self.client.post(
            reverse("edit_activity", args=[quiz.id]),
            {"title": "Titre modifié après publication", "activity_type": "QUIZ"},
        )
        quiz.refresh_from_db()
        sequence.refresh_from_db()
        self.assertEqual(get_response.status_code, 302)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(quiz.title, "Quiz de test")
        self.assertFalse(sequence.has_unreviewed_changes)

    def test_editing_an_activity_shared_with_a_validated_sequence_is_refused(self):
        first_sequence, first_session, quiz = self.make_published_quiz()
        draft_sequence = self.make_sequence(name="Séquence partagée")
        self.make_session(draft_sequence).activities.add(quiz)

        response = self.client.post(
            reverse("edit_activity", args=[quiz.id]),
            {"title": "Titre partagé", "activity_type": "QUIZ"},
        )

        quiz.refresh_from_db()
        first_sequence.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(quiz.title, "Quiz de test")
        self.assertFalse(first_sequence.has_unreviewed_changes)

    def test_adding_an_activity_flags_the_sequence(self):
        self.client.post(
            reverse("manage_session", args=[self.session.id]),
            {
                "title": "Activité ajoutée",
                "activity_type": "COURSE",
                "content": "Contenu",
            },
        )
        self.sequence.refresh_from_db()
        self.assertTrue(self.sequence.has_unreviewed_changes)

    def test_adding_a_question_flags_the_sequence(self):
        quiz = self.make_quiz(self.session, questions=0)
        self.client.post(
            reverse("manage_quiz_questions", args=[quiz.id]),
            {
                "text": "Nouvelle question",
                "order": 1,
                "choice_1": "Oui",
                "choice_2": "Non",
                "choice_3": "",
                "choice_4": "",
                "correct_choice": "1",
            },
        )
        self.sequence.refresh_from_db()
        self.assertTrue(self.sequence.has_unreviewed_changes)


class ValidatedSequenceReadOnlyTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence, self.session, self.quiz = self.make_published_quiz()
        self.question = self.quiz.questions.get()
        self.login(self.designer)

    def test_the_session_page_hides_edit_actions(self):
        response = self.client.get(
            reverse("manage_session", args=[self.sequence.id, self.session.id])
        )

        self.assertContains(response, "consultation seule")
        self.assertNotContains(response, reverse("edit_activity", args=[self.quiz.id]))
        self.assertNotContains(
            response,
            reverse("manage_quiz_questions", args=[self.quiz.id]),
        )
        self.assertNotContains(response, 'id="addActivityModal"')

    def test_the_sequence_page_hides_session_editing(self):
        response = self.client.get(reverse("manage_sequence", args=[self.sequence.id]))

        self.assertNotContains(response, reverse("edit_session", args=[self.session.id]))
        self.assertNotContains(response, 'id="addSessionModal"')
        self.assertContains(
            response,
            reverse("create_variant", args=[self.sequence.id]),
        )

    def test_creating_an_activity_in_a_validated_session_is_refused(self):
        response = self.client.post(
            reverse("manage_session", args=[self.session.id]),
            {"title": "Activité ajoutée", "activity_type": "COURSE", "content": "Contenu"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Activity.objects.filter(title="Activité ajoutée").exists())

    def test_editing_the_sequence_or_adding_a_session_is_refused(self):
        intention = self.client.post(
            reverse("manage_sequence", args=[self.sequence.id]),
            {
                "save_intention": "1",
                "tags": "modifié",
                "objectives": "Objectif modifié",
                "modalities": "Modalité modifiée",
            },
        )
        add_session = self.client.post(
            reverse("manage_sequence", args=[self.sequence.id]),
            {"add_session": "1", "name": "Nouvelle séance", "objective": ""},
        )

        self.sequence.refresh_from_db()
        self.assertEqual(intention.status_code, 302)
        self.assertEqual(add_session.status_code, 302)
        self.assertEqual(self.sequence.tags, "")
        self.assertFalse(
            self.sequence.sessions.filter(name="Nouvelle séance").exists()
        )

    def test_adding_a_question_to_a_validated_quiz_is_refused(self):
        response = self.client.post(
            reverse("manage_quiz_questions", args=[self.quiz.id]),
            {
                "text": "Nouvelle question",
                "order": 2,
                "choice_1": "Oui",
                "choice_2": "Non",
                "choice_3": "",
                "choice_4": "",
                "correct_choice": "1",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.quiz.questions.count(), 1)

    def test_question_pages_and_deletion_are_refused(self):
        for name, args in (
            ("manage_quiz_questions", [self.quiz.id]),
            ("manage_question_choices", [self.question.id]),
        ):
            with self.subTest(name=name):
                response = self.client.get(reverse(name, args=args))
                self.assertEqual(response.status_code, 302)

        delete = self.client.post(
            reverse("delete_question", args=[self.question.id])
        )

        self.assertEqual(delete.status_code, 302)
        self.assertTrue(
            self.quiz.questions.filter(pk=self.question.pk).exists()
        )   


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
        """Rapport 2.4 : l'acceptation retire l'activité à la classe qui l'a proposée."""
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


class ForkViewTests(RevisetechTestCase):
    def test_designer_forks_a_validated_sequence(self):
        original = self.make_sequence(status="VALIDEE")
        self.make_session(original)
        self.login(self.designer)

        response = self.client.post(reverse("create_variant", args=[original.id]))

        variant = original.variants.get()
        self.assertRedirects(response, reverse("manage_sequence", args=[variant.id]))
        self.assertEqual(variant.creator, self.designer)
        self.assertEqual(variant.status, "EN_COURS")

    def test_any_designer_can_fork_a_validated_sequence(self):
        original = self.make_sequence(status="VALIDEE")
        self.login(self.other_designer)

        response = self.client.post(reverse("create_variant", args=[original.id]))

        variant = original.variants.get()
        self.assertRedirects(response, reverse("manage_sequence", args=[variant.id]))
        self.assertEqual(variant.creator, self.other_designer)

    def test_designer_cannot_fork_a_draft(self):
        original = self.make_sequence(status="EN_COURS")
        self.login(self.designer)

        response = self.client.post(reverse("create_variant", args=[original.id]))

        self.assertRedirects(response, reverse("designer_dashboard"))
        self.assertFalse(original.variants.exists())

    def test_validated_sequence_page_offers_the_variant_button(self):
        original = self.make_sequence(status="VALIDEE")
        self.login(self.designer)

        response = self.client.get(reverse("manage_sequence", args=[original.id]))

        self.assertContains(response, reverse("create_variant", args=[original.id]))

    def test_draft_sequence_page_has_no_variant_button(self):
        original = self.make_sequence(status="EN_COURS")
        self.login(self.designer)

        response = self.client.get(reverse("manage_sequence", args=[original.id]))

        self.assertNotContains(response, reverse("create_variant", args=[original.id]))


class DesignerValidatedTests(RevisetechTestCase):
    def test_validated_page_splits_own_and_other_sequences_by_chapter(self):
        mine = self.make_sequence(name="Ma séquence validée", status="VALIDEE")
        self.make_session(mine, name="Séance validée")
        self.make_sequence(
            name="Autre séquence validée",
            status="VALIDEE",
            creator=self.other_designer,
        )
        self.make_sequence(name="Brouillon")

        self.login(self.designer)
        response = self.client.get(reverse("designer_validated"))

        self.assertContains(response, "Ma séquence validée")
        self.assertContains(response, "Autre séquence validée")
        self.assertNotContains(response, "Brouillon")
        self.assertContains(response, self.chapter.name)
        self.assertContains(response, "stretched-link", count=2)        

    def test_only_other_designers_cards_show_the_author_in_a_pill(self):
        self.designer.first_name = "Ada"
        self.designer.save()
        self.other_designer.first_name = "Bob"
        self.other_designer.save()
        self.make_sequence(name="Ma séquence validée", status="VALIDEE")
        self.make_sequence(
            name="Autre séquence validée",
            status="VALIDEE",
            creator=self.other_designer,
        )
        self.login(self.designer)

        response = self.client.get(reverse("designer_validated"))

        self.assertNotContains(response, "Ada")
        self.assertContains(response, "Bob")
        self.assertContains(
            response,
            '<span class="badge rounded-pill bg-light text-body border">',
            count=1,
        )

    def test_the_breadcrumbs_go_straight_from_home_to_validated_sequences(self):
        self.login(self.designer)

        response = self.client.get(reverse("designer_validated"))

        self.assertEqual(
            [crumb["label"] for crumb in response.context["breadcrumbs"]],
            ["Accueil", "Séquences validées"],
        )

    def test_validated_page_is_closed_to_teachers(self):
        self.login(self.teacher)
        response = self.client.get(reverse("designer_validated"))
        self.assertEqual(response.status_code, 403)

    def test_a_validated_sequence_returns_to_the_validated_list(self):
        sequence = self.make_sequence(status="VALIDEE")
        self.login(self.designer)

        response = self.client.get(
            reverse("manage_sequence", args=[sequence.id])
        )

        self.assertContains(
            response,
            f'href="{reverse("designer_validated")}"',
        )

    def test_a_draft_sequence_still_returns_to_the_atelier(self):
        sequence = self.make_sequence(status="EN_COURS")
        self.login(self.designer)

        response = self.client.get(
            reverse("manage_sequence", args=[sequence.id])
        )

        self.assertContains(
            response,
            f'href="{reverse("designer_dashboard")}"',
        )


class DesignerAtelierTests(RevisetechTestCase):
    def test_the_atelier_shows_each_session_inside_its_sequence(self):
        sequence = self.make_sequence(name="Ma séquence")
        self.make_session(sequence, name="Séance dans la carte")

        self.login(self.designer)
        response = self.client.get(reverse("designer_dashboard"))

        self.assertContains(response, "Ma séquence")
        self.assertContains(response, "Séance dans la carte")
        self.assertContains(response, "stretched-link")

    def test_the_atelier_shows_the_work_progress_of_a_sequence(self):
        sequence = self.make_sequence(name="Séquence en cours")
        ready = self.make_session(sequence, order=1, name="Séance prête")
        self.make_quiz(ready, title="Quiz de la séance")
        self.make_session(sequence, order=2, name="Séance à remplir")
        self.login(self.designer)

        response = self.client.get(reverse("designer_dashboard"))

        self.assertContains(response, "1/2")
        self.assertContains(response, "50 %")
        self.assertContains(response, "En cours : Séance à remplir")
        self.assertContains(response, "progress-bar")

    def test_a_sequence_with_every_session_filled_is_terminée(self):
        sequence = self.make_sequence(name="Séquence prête")
        ready = self.make_session(sequence, order=1, name="Séance prête")
        self.make_quiz(ready, title="Quiz de la séance")
        self.login(self.designer)

        response = self.client.get(reverse("designer_dashboard"))

        self.assertContains(response, "1/1")
        self.assertContains(response, "100 %")
        self.assertContains(response, "Terminé")
        self.assertContains(response, "Toutes les séances sont prêtes.")

    def test_the_atelier_shows_chapter_tabs_with_the_total_counter(self):
        self.make_sequence(name="Séquence alpha")
        other_chapter = self.subject.chapters.create(name="Chapitre 2")
        self.make_sequence(name="Séquence beta", chapter=other_chapter)
        self.login(self.designer)

        response = self.client.get(reverse("designer_dashboard"))

        self.assertContains(response, 'data-bs-toggle="pill"', count=2)
        self.assertContains(response, "Chapitre 1")
        self.assertContains(response, "Chapitre 2")
        self.assertContains(response, "tab-content")

    def test_the_atelier_hides_other_designers_sequences_and_section_titles(self):
        self.make_sequence(name="Ma séquence")
        self.make_sequence(name="Séquence voisine", creator=self.other_designer)
        self.login(self.designer)

        response = self.client.get(reverse("designer_dashboard"))

        self.assertContains(response, "Ma séquence")
        self.assertNotContains(response, "Séquence voisine")
        self.assertNotContains(response, "Mes séquences")
        self.assertNotContains(response, "Séquences des autres concepteurs")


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
            "sequence": "sequence.schema.json",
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


class ChallengeActivityTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence()
        self.session = self.make_session(self.sequence)
        self.quiz = self.make_quiz(self.session, title="Quiz de test")

    def edit(self, **fields):
        data = {
            "title": self.quiz.title,
            "activity_type": "QUIZ",
            "content": "",
            "external_url": "",
            "is_challenge": "",
            "difficulty": "",
            "objective": "",
        }
        data.update(fields)
        return self.client.post(reverse("edit_activity", args=[self.quiz.id]), data)

    def test_a_challenge_keeps_its_difficulty_and_objective(self):
        self.login(self.designer)
        response = self.edit(
            is_challenge="on",
            difficulty="3",
            objective="Mobiliser toute la séquence.",
        )

        self.assertRedirects(
            response,
            reverse("manage_session", args=[self.session.id]),
            fetch_redirect_response=False,
        )
        self.quiz.refresh_from_db()
        self.assertTrue(self.quiz.is_challenge)
        self.assertEqual(self.quiz.difficulty, 3)
        self.assertEqual(self.quiz.objective, "Mobiliser toute la séquence.")

    def test_a_challenge_without_difficulty_is_refused(self):
        self.login(self.designer)
        response = self.edit(is_challenge="on")

        self.assertEqual(response.status_code, 200)
        self.assertIn("difficulty", response.context["form"].errors)
        self.quiz.refresh_from_db()
        self.assertFalse(self.quiz.is_challenge)

    def test_an_activity_that_is_not_a_challenge_drops_the_difficulty(self):
        self.quiz.is_challenge = True
        self.quiz.difficulty = 2
        self.quiz.save()

        self.login(self.designer)
        self.edit(difficulty="2")

        self.quiz.refresh_from_db()
        self.assertFalse(self.quiz.is_challenge)
        self.assertIsNone(self.quiz.difficulty)

    def test_the_challenge_fields_live_inside_the_accordion(self):
        self.login(self.designer)
        content = self.client.get(
            reverse("edit_activity", args=[self.quiz.id])
        ).content.decode()

        self.assertIn('id="challenge-fields-toggle"', content)
        self.assertEqual(content.count('id="id_difficulty"'), 1)
        self.assertLess(
            content.index('id="challenge-fields"'),
            content.index('id="id_difficulty"'),
        )

    def test_the_new_activity_modal_has_the_challenge_accordion(self):
        self.login(self.designer)
        response = self.client.get(
            reverse("manage_session", args=[self.sequence.id, self.session.id])
        )

        self.assertContains(response, 'id="challenge-fields-toggle"')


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
        sequence = self.make_sequence(status="VALIDEE")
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
            env={"DJANGO_SETTINGS_MODULE": "config.settings_test"},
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
                "import_sequence_plan",
                "import_session_detail",
                "list_chapters",
                "list_sequences",
            ],
        )


SEQUENCE_PLAN = {
    "schema_version": 1,
    "name": "Binaire",
    "objectives": "Compter en binaire.",
    "tags": "binaire",
    "planned_sessions": [
        {"name": "Découverte", "objective": "Compter", "session_type": "COURSE"},
        {"name": "Travaux pratiques", "session_type": "TP"},
    ],
}

SESSION_PLAN = {
    "schema_version": 1,
    "sessions": [
        {"name": "Séance ajoutée", "objective": "Convertir", "session_type": "TD"},
    ],
}

SESSION_DETAIL_PLAN = {
    "schema_version": 1,
    "phases": [
        {
            "name": "Mise en situation",
            "duration_minutes": 10,
            "instructions": "Présenter le binaire.",
        },
        {
            "name": "Exercice",
            "instructions": "Faire l'exercice.",
            "activity": {
                "type": "EXERCISE",
                "title": "Conversion",
                "content": "Convertir 5 en binaire.",
            },
        },
    ],
}


class McpImportToolTests(RevisetechTestCase):
    def test_a_sequence_plan_is_created_as_a_draft_for_the_designer(self):
        result = mcp_server.import_sequence_plan(
            self.designer, self.chapter.pk, SEQUENCE_PLAN
        )

        sequence = Sequence.objects.get(pk=result["id"])
        self.assertEqual(sequence.status, "EN_COURS")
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
        self.assertEqual(result["status"], "EN_COURS")
        self.assertEqual(result["url"], reverse("manage_sequence", args=[sequence.pk]))

    def test_a_sequence_plan_outside_the_schema_is_refused(self):
        plan = {"schema_version": 1, "planned_sessions": [{"name": "Sans titre"}]}

        with self.assertRaises(ToolError):
            mcp_server.import_sequence_plan(self.designer, self.chapter.pk, plan)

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
        sequence = self.make_sequence(status="VALIDEE")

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
        sequence = self.make_sequence(status="VALIDEE")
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
        self.assertEqual(sequence.status, "EN_COURS")
        self.assertEqual(sequence.sessions.count(), 2)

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


class ActivityBankTests(RevisetechTestCase):
    def test_designer_bank_lists_validated_and_accepted_activities_without_class_form(self):
        _, _, quiz = self.make_published_quiz()
        accepted = Activity.objects.create(
            title="Activité acceptée",
            activity_type="COURSE",
        )
        ActivityProposal.objects.create(
            activity=accepted,
            teacher=self.teacher,
            status="ACCEPTED",
        )
        self.login(self.designer)

        response = self.client.get(reverse("activity_bank"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["bank_mode"], "designer")
        self.assertEqual(
            [crumb["label"] for crumb in response.context["breadcrumbs"]],
            ["Accueil", "Banque des activités"],
        )
        self.assertContains(response, quiz.title)
        self.assertContains(response, accepted.title)
        self.assertContains(response, "row-cols-lg-6")
        self.assertNotContains(response, 'name="class_id"')

    def test_challenges_live_in_the_purple_tab_and_not_in_type_tabs(self):
        challenge = Activity.objects.create(
            title="Défi binaire",
            activity_type="EXERCISE",
            is_challenge=True,
            difficulty=1,
        )
        ActivityProposal.objects.create(
            activity=challenge,
            teacher=self.teacher,
            status="ACCEPTED",
        )
        self.login(self.designer)

        response = self.client.get(reverse("activity_bank"))

        tabs = {tab["key"]: tab["activities"] for tab in response.context["tabs"]}
        self.assertIn(challenge, tabs["defis"])
        self.assertNotIn(challenge, tabs["exercices"])
        self.assertContains(response, "bank-tab--defis")
        self.assertContains(response, "Défi binaire")

    def test_whiteboards_have_their_bank_tab(self):
        board = Activity.objects.create(
            title="Tableau de test",
            activity_type="WHITEBOARD",
        )
        ActivityProposal.objects.create(
            activity=board,
            teacher=self.teacher,
            status="ACCEPTED",
        )
        self.login(self.designer)

        response = self.client.get(reverse("activity_bank"))

        tabs = {
            tab["key"]: tab["activities"]
            for tab in response.context["tabs"]
        }
        self.assertIn(board, tabs["tableaux"])
        self.assertContains(response, "Tableaux blancs")

    def test_reuse_count_counts_direct_clones(self):
        _, _, quiz = self.make_published_quiz()
        clone_activity(quiz, creator=self.other_designer)
        first_clone = clone_activity(quiz, creator=self.teacher)
        clone_activity(first_clone, creator=self.teacher)
        self.login(self.designer)

        response = self.client.get(reverse("activity_bank"))

        listed = next(
            item
            for item in response.context["tabs"][0]["activities"]
            if item.pk == quiz.pk
        )
        self.assertEqual(listed.reuse_count, 2)
        self.assertContains(response, "2 réutilisations")

    def test_a_card_click_leads_to_the_activity_detail(self):
        activity = Activity.objects.create(
            title="Activité détaillée",
            activity_type="COURSE",
            objective="Comprendre le binaire.",
            content="Description complète.",
            external_url="https://example.com/binaire",
        )
        ActivityProposal.objects.create(
            activity=activity,
            teacher=self.teacher,
            status="ACCEPTED",
        )
        self.login(self.designer)

        bank = self.client.get(reverse("activity_bank"))
        detail = self.client.get(reverse("activity_detail", args=[activity.id]))

        self.assertContains(bank, "stretched-link")
        self.assertContains(bank, reverse("activity_detail", args=[activity.id]))
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "Comprendre le binaire.")
        self.assertContains(detail, "Description complète.")
        self.assertContains(detail, "https://example.com/binaire")

    def test_the_use_button_opens_a_modal_with_details_and_class_form(self):
        activity = Activity.objects.create(
            title="Activité modale",
            activity_type="COURSE",
            objective="Objectif de la modale.",
            content="Description de la modale.",
        )
        ActivityProposal.objects.create(
            activity=activity,
            teacher=self.teacher,
            status="ACCEPTED",
        )
        self.login(self.teacher)

        response = self.client.get(reverse("teacher:activity_bank"))

        self.assertContains(
            response,
            f'data-bs-target="#activity-action-{activity.id}"',
        )
        self.assertContains(response, f'id="activity-action-{activity.id}"')
        self.assertContains(
            response,
            f'form="activity-use-form-{activity.id}"',
        )
        self.assertContains(response, "Objectif de la modale.")
        self.assertContains(response, "Description de la modale.")

    def test_teacher_bank_uses_the_same_grid_with_class_form(self):
        _, _, quiz = self.make_published_quiz()
        self.login(self.teacher)

        response = self.client.get(reverse("teacher:activity_bank"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["bank_mode"], "teacher")
        self.assertContains(response, quiz.title)
        self.assertContains(response, 'name="class_id"')

    def test_teacher_cannot_open_the_designer_bank(self):
        self.login(self.teacher)

        response = self.client.get(reverse("activity_bank"))

        self.assertEqual(response.status_code, 403)


class BankCloneTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.source_sequence, self.source_session, self.source_quiz = (
            self.make_published_quiz()
        )
        self.target_sequence = self.make_sequence(name="Ma séquence cible")
        self.target_session = self.make_session(
            self.target_sequence, name="Séance cible"
        )
        self.login(self.designer)

    def test_the_designer_bank_offers_a_clone_form(self):
        response = self.client.get(reverse("activity_bank"))

        self.assertContains(
            response,
            reverse("clone_bank_activity", args=[self.source_quiz.id]),
        )
        self.assertContains(response, 'name="session_id"')
        self.assertContains(response, self.target_session.name)

    def test_cloning_creates_an_owned_copy_and_opens_it_for_editing(self):
        response = self.client.post(
            reverse("clone_bank_activity", args=[self.source_quiz.id]),
            {},
        )
        clone = Activity.objects.get(cloned_from=self.source_quiz)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response["Location"],
            reverse("edit_activity", args=[clone.id]),
        )
        self.assertEqual(clone.creator, self.designer)
        self.assertFalse(clone.is_local)
        self.assertEqual(clone.title, f"{self.source_quiz.title} (Copie)")
        self.assertEqual(
            clone.questions.count(),
            self.source_quiz.questions.count(),
        )
        self.assertFalse(clone.sessions.exists())

        edit = self.client.get(reverse("edit_activity", args=[clone.id]))
        questions = self.client.get(
            reverse("manage_quiz_questions", args=[clone.id])
        )
        self.assertEqual(edit.status_code, 200)
        self.assertContains(edit, "Rattacher à une séance")
        self.assertEqual(questions.status_code, 200)

    def test_cloning_into_a_session_attaches_and_flags_the_sequence(self):
        response = self.client.post(
            reverse("clone_bank_activity", args=[self.source_quiz.id]),
            {"session_id": self.target_session.id},
        )
        clone = Activity.objects.get(cloned_from=self.source_quiz)

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            SessionActivity.objects.filter(
                session=self.target_session,
                activity=clone,
            ).exists()
        )
        self.target_sequence.refresh_from_db()
        self.assertTrue(self.target_sequence.has_unreviewed_changes)

    def test_a_detached_clone_can_be_attached_later(self):
        self.client.post(
            reverse("clone_bank_activity", args=[self.source_quiz.id]),
            {},
        )
        clone = Activity.objects.get(cloned_from=self.source_quiz)

        response = self.client.post(
            reverse("attach_activity_to_session", args=[clone.id]),
            {"session_id": self.target_session.id},
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            SessionActivity.objects.filter(
                session=self.target_session,
                activity=clone,
            ).exists()
        )
        self.target_sequence.refresh_from_db()
        self.assertTrue(self.target_sequence.has_unreviewed_changes)

    def test_the_owner_can_turn_the_clone_into_an_exercise_or_challenge(self):
        self.client.post(
            reverse("clone_bank_activity", args=[self.source_quiz.id]),
            {},
        )
        clone = Activity.objects.get(cloned_from=self.source_quiz)

        response = self.client.post(
            reverse("edit_activity", args=[clone.id]),
            {
                "title": clone.title,
                "activity_type": "EXERCISE",
                "is_challenge": "on",
                "difficulty": "2",
                "objective": "Mobiliser la séquence.",
                "content": "Consignes.",
                "external_url": "",
            },
        )

        clone.refresh_from_db()
        self.source_quiz.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(clone.activity_type, "EXERCISE")
        self.assertTrue(clone.is_challenge)
        self.assertEqual(clone.difficulty, 2)
        self.assertEqual(self.source_quiz.activity_type, "QUIZ")
        self.assertFalse(self.source_quiz.is_challenge)

    def test_the_owner_can_add_questions_to_a_detached_clone(self):
        self.client.post(
            reverse("clone_bank_activity", args=[self.source_quiz.id]),
            {},
        )
        clone = Activity.objects.get(cloned_from=self.source_quiz)

        response = self.client.post(
            reverse("manage_quiz_questions", args=[clone.id]),
            {
                "text": "Nouvelle question",
                "order": 2,
                "choice_1": "Oui",
                "choice_2": "Non",
                "choice_3": "",
                "choice_4": "",
                "correct_choice": "1",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(clone.questions.count(), 2)

    def test_another_designer_cannot_edit_or_attach_the_clone(self):
        self.client.post(
            reverse("clone_bank_activity", args=[self.source_quiz.id]),
            {},
        )
        clone = Activity.objects.get(cloned_from=self.source_quiz)
        self.login(self.other_designer)

        edit = self.client.get(reverse("edit_activity", args=[clone.id]))
        attach = self.client.post(
            reverse("attach_activity_to_session", args=[clone.id]),
            {"session_id": self.target_session.id},
        )

        self.assertEqual(edit.status_code, 404)
        self.assertEqual(attach.status_code, 404)

    def test_a_draft_activity_cannot_be_cloned_from_the_bank(self):
        draft = self.make_quiz(
            self.make_session(self.make_sequence()),
            title="Brouillon",
        )

        response = self.client.post(
            reverse("clone_bank_activity", args=[draft.id]),
            {},
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(Activity.objects.filter(cloned_from=draft).exists())


class ClonedActivitiesAccordionTests(RevisetechTestCase):
    def make_source(self):
        source = Activity.objects.create(
            title="Source partagée",
            activity_type="COURSE",
        )
        ActivityProposal.objects.create(
            activity=source,
            teacher=self.teacher,
            status="ACCEPTED",
        )
        return source

    def test_the_designer_sees_only_own_clones_in_a_collapsed_accordion(self):
        source = self.make_source()
        mine = clone_activity(source, creator=self.designer)
        theirs = clone_activity(source, creator=self.other_designer)
        self.login(self.designer)

        response = self.client.get(reverse("activity_bank"))

        self.assertEqual(response.context["clones_count"], 1)
        self.assertEqual(list(response.context["clones"]), [mine])
        self.assertContains(response, "Activités clonées et modifiées")
        self.assertContains(response, "accordion-button collapsed")
        self.assertContains(response, 'data-bs-target="#clonedActivities"')
        self.assertContains(response, reverse("edit_activity", args=[mine.id]))
        self.assertNotContains(response, reverse("edit_activity", args=[theirs.id]))

    def test_show_more_button_only_appears_beyond_two_rows(self):
        source = self.make_source()
        clones = [
            clone_activity(source, creator=self.designer)
            for _ in range(12)
        ]
        self.login(self.designer)

        response = self.client.get(reverse("activity_bank"))

        self.assertEqual(len(response.context["clones"]), 12)
        self.assertEqual(list(response.context["more_clones"]), [])
        self.assertNotContains(response, "En voir plus…")

        extra = clone_activity(source, creator=self.designer)
        response = self.client.get(reverse("activity_bank"))

        self.assertEqual(len(response.context["clones"]), 12)
        self.assertIn(extra, response.context["clones"])
        self.assertEqual(list(response.context["more_clones"]), [clones[0]])
        self.assertContains(response, "En voir plus…")
        self.assertContains(
            response,
            reverse("edit_activity", args=[extra.id]),
        )

    def test_the_teacher_bank_has_no_personal_clone_accordion(self):
        source = self.make_source()
        clone_activity(source, creator=self.designer)
        self.login(self.teacher)

        response = self.client.get(reverse("teacher:activity_bank"))

        self.assertNotIn("clones_count", response.context)
        self.assertNotContains(response, "Activités clonées et modifiées")


def _office_zip(members):
        """Build a minimal Office archive for document reader tests."""
        buffer = BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            for name, content in members.items():
                archive.writestr(name, content)
        return buffer.getvalue()


class EditableDocumentTests(SimpleTestCase):
    def test_a_tex_document_is_read_as_text(self):
        upload = SimpleUploadedFile(
            "cours.tex", "\\section{Binaire}\n0 et 1".encode("utf-8")
        )
        self.assertEqual(
            read_editable_document(upload), "\\section{Binaire}\n0 et 1"
        )

    def test_an_xml_document_is_read_as_text(self):
        upload = SimpleUploadedFile(
            "cours.xml", "<cours>Binaire</cours>".encode("utf-8")
        )
        self.assertEqual(read_editable_document(upload), "<cours>Binaire</cours>")

    def test_a_windows_encoded_document_is_read_without_refusal(self):
        upload = SimpleUploadedFile(
            "cours.tex", "L’été en binaire".encode("cp1252")
        )
        self.assertEqual(read_editable_document(upload), "L’été en binaire")

    def test_a_utf16_document_with_bom_is_read_as_text(self):
        upload = SimpleUploadedFile("cours.tex", "Binaire".encode("utf-16"))
        self.assertEqual(read_editable_document(upload), "Binaire")

    def test_a_pdf_document_is_refused(self):
        upload = SimpleUploadedFile(
            "cours.pdf", b"%PDF-1.4", content_type="application/pdf"
        )
        with self.assertRaisesMessage(
            ValidationError, "Les PDF ne sont pas acceptés"
        ):
            read_editable_document(upload)

    def test_an_oversized_document_is_refused(self):
        upload = SimpleUploadedFile("cours.tex", b"a" * (512 * 1024 + 1))
        with self.assertRaisesMessage(ValidationError, "taille maximale"):
            read_editable_document(upload)

    def test_a_binary_document_is_refused(self):
        upload = SimpleUploadedFile("cours.tex", b"\x00\x01\x02")
        with self.assertRaisesMessage(ValidationError, "fichier texte"):
            read_editable_document(upload)

    def test_an_empty_document_is_refused(self):
        upload = SimpleUploadedFile("cours.tex", b"   \n")
        with self.assertRaisesMessage(ValidationError, "vide"):
            read_editable_document(upload)

    def test_a_docx_document_is_read_as_text(self):
        document = _office_zip({
            "word/document.xml": (
                '<w:document xmlns:w="http://schemas.openxmlformats.org/'
                'wordprocessingml/2006/main"><w:body>'
                "<w:p><w:r><w:t>Binaire</w:t></w:r></w:p>"
                "<w:p><w:r><w:t>0 et 1</w:t></w:r></w:p>"
                "</w:body></w:document>"
            )
        })
        upload = SimpleUploadedFile("cours.docx", document)
        self.assertEqual(read_editable_document(upload), "Binaire\n0 et 1")

    def test_a_pptx_document_is_read_as_text_by_slide(self):
        document = _office_zip({
            "ppt/slides/slide1.xml": (
                '<p:sld xmlns:p="http://schemas.openxmlformats.org/'
                'presentationml/2006/main" '
                'xmlns:a="http://schemas.openxmlformats.org/'
                'drawingml/2006/main"><p:cSld><p:spTree><p:sp><p:txBody>'
                "<a:p><a:r><a:t>Le binaire</a:t></a:r></a:p>"
                "<a:p><a:r><a:t>0 et 1</a:t></a:r></a:p>"
                "</p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
            ),
            "ppt/slides/slide2.xml": (
                '<p:sld xmlns:p="http://schemas.openxmlformats.org/'
                'presentationml/2006/main" '
                'xmlns:a="http://schemas.openxmlformats.org/'
                'drawingml/2006/main"><p:cSld><p:spTree><p:sp><p:txBody>'
                "<a:p><a:r><a:t>Exercices</a:t></a:r></a:p>"
                "</p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
            ),
        })
        upload = SimpleUploadedFile("cours.pptx", document)
        self.assertEqual(
            read_editable_document(upload),
            "Diapositive 1\nLe binaire\n0 et 1"
            "\n\nDiapositive 2\nExercices",
        )

    def test_a_broken_office_document_is_refused(self):
        upload = SimpleUploadedFile("cours.docx", b"pas une archive")
        with self.assertRaisesMessage(ValidationError, "Word"):
            read_editable_document(upload)


class StubDeepSeekService:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def complete(self, system, user, max_tokens=300):
        self.calls.append((system, user, max_tokens))
        return self.response


class GenerationTests(SimpleTestCase):
    ACTIVITY = {
        "schema_version": 1,
        "title": "Exercice de conversion",
        "type": "EXERCISE",
        "is_challenge": False,
        "content": "Convertis 101 en décimal.",
    }

    def test_generation_is_disabled_by_default(self):
        service = StubDeepSeekService("{}")
        with override_settings(AI_GENERATION_ENABLED=False):
            with self.assertRaisesMessage(GenerationError, "désactivée"):
                generate_document("activity", "support", service=service)
        self.assertEqual(service.calls, [])

    @override_settings(AI_GENERATION_ENABLED=True)
    def test_an_activity_is_generated_and_validated(self):
        service = StubDeepSeekService(json.dumps(self.ACTIVITY))
        data = generate_document(
            "activity",
            "Support de cours sur le binaire.",
            context="Type demandé : EXERCISE.",
            service=service,
        )

        self.assertEqual(data, self.ACTIVITY)
        system, user, max_tokens = service.calls[0]
        self.assertIn(prompt_text("activity"), system)
        self.assertIn('"schema_version"', system)
        self.assertIn("UTF-8", system)
        self.assertIn("Type demandé : EXERCISE.", user)
        self.assertIn("Support de cours sur le binaire.", user)
        self.assertEqual(max_tokens, GENERATION_MAX_TOKENS)

    @override_settings(AI_GENERATION_ENABLED=True)
    def test_a_malformed_response_is_refused(self):
        service = StubDeepSeekService("pas du json")
        with self.assertRaisesMessage(GenerationError, "JSON lisible"):
            generate_document("activity", "support", service=service)

    @override_settings(AI_GENERATION_ENABLED=True)
    def test_a_response_outside_the_schema_is_refused(self):
        broken = dict(self.ACTIVITY, is_challenge=True)
        service = StubDeepSeekService(json.dumps(broken))
        with self.assertRaises(GenerationError):
            generate_document("activity", "support", service=service)

    @override_settings(AI_GENERATION_ENABLED=True, DEEPSEEK_API_KEY="")
    def test_a_missing_key_is_reported(self):
        with self.assertRaisesMessage(GenerationError, "pas configuré"):
            generate_document("activity", "support")


class SequenceGenerationTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.designer)

    def test_the_generation_page_offers_the_common_form(self):
        response = self.client.get(reverse("sequence_generation"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Générer une séquence")
        self.assertContains(response, 'id="id_document"')
        self.assertContains(response, 'id="id_chapter"')
        self.assertContains(response, "DeepSeek")
        self.assertContains(response, reverse("construction_guide"))
        self.assertNotContains(response, "sequence_json")

    def test_the_advanced_guide_links_to_the_direct_generation(self):
        response = self.client.get(reverse("construction_guide"))

        self.assertContains(response, "Méthode avancée")
        self.assertContains(response, reverse("sequence_generation"))

    def test_the_prompt_library_documents_the_advanced_method(self):
        response = self.client.get(reverse("prompt_library"))

        self.assertContains(response, "Méthode avancée")

    @override_settings(AI_GENERATION_ENABLED=True)
    def test_a_document_generates_a_draft_sequence(self):
        upload = SimpleUploadedFile(
            "cours.tex", "Cours sur le binaire.".encode("utf-8")
        )
        with patch(
            "apps.authoring.views.sequences.generate_document",
            return_value=SEQUENCE_PLAN,
        ) as generate:
            response = self.client.post(
                reverse("sequence_generation"),
                {"chapter": self.chapter.pk, "document": upload},
            )

        sequence = Sequence.objects.get(creator=self.designer)
        self.assertRedirects(
            response,
            reverse("manage_sequence", args=[sequence.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(sequence.status, "EN_COURS")
        self.assertEqual(sequence.sessions.count(), 2)
        generate.assert_called_once_with("sequence", "Cours sur le binaire.")

    def test_a_pdf_is_refused_before_calling_the_model(self):
        upload = SimpleUploadedFile(
            "cours.pdf", b"%PDF-1.4", content_type="application/pdf"
        )
        with patch(
            "apps.authoring.views.sequences.generate_document"
        ) as generate:
            response = self.client.post(
                reverse("sequence_generation"),
                {"chapter": self.chapter.pk, "document": upload},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn("document", response.context["form"].errors)
        generate.assert_not_called()
        self.assertFalse(
            Sequence.objects.filter(creator=self.designer).exists()
        )

    @override_settings(AI_GENERATION_ENABLED=True)
    def test_a_generation_error_is_shown_on_the_form(self):
        upload = SimpleUploadedFile(
            "cours.tex", "Cours sur le binaire.".encode("utf-8")
        )
        with patch(
            "apps.authoring.views.sequences.generate_document",
            side_effect=GenerationError("Le service d'IA n'a pas répondu."),
        ):
            response = self.client.post(
                reverse("sequence_generation"),
                {"chapter": self.chapter.pk, "document": upload},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Le service d'IA n'a pas répondu.",
            response.context["form"].non_field_errors(),
        )
        self.assertFalse(
            Sequence.objects.filter(creator=self.designer).exists()
        )

    @override_settings(AI_GENERATION_ENABLED=False)
    def test_the_closed_flag_reports_without_creating_a_sequence(self):
        upload = SimpleUploadedFile(
            "cours.tex", "Cours sur le binaire.".encode("utf-8")
        )
        response = self.client.post(
            reverse("sequence_generation"),
            {"chapter": self.chapter.pk, "document": upload},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "La génération par IA est désactivée.")
        self.assertFalse(
            Sequence.objects.filter(creator=self.designer).exists()
        )

    def test_teachers_cannot_open_the_sequence_generation(self):
        self.login(self.teacher)
        response = self.client.get(reverse("sequence_generation"))

        self.assertEqual(response.status_code, 403)


class SessionGenerationTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(status="EN_COURS")
        self.session = self.make_session(
            self.sequence, order=1, name="Portes logiques"
        )
        self.login(self.designer)

    def test_the_generation_page_offers_the_common_form(self):
        response = self.client.get(
            reverse("session_generation", args=[self.session.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Générer une séance")
        self.assertContains(response, 'id="id_document"')
        self.assertContains(response, "DeepSeek")
        self.assertContains(
            response,
            reverse(
                "session_detail_construction_guide",
                args=[self.session.pk],
            ),
        )
        self.assertNotContains(response, "session_detail_json")

    def test_the_advanced_guide_links_to_the_direct_generation(self):
        response = self.client.get(
            reverse(
                "session_detail_construction_guide",
                args=[self.session.pk],
            )
        )

        self.assertContains(response, "Méthode avancée")
        self.assertContains(
            response,
            reverse("session_generation", args=[self.session.pk]),
        )

    def test_the_session_page_links_to_the_ai_generation(self):
        response = self.client.get(
            reverse(
                "manage_session",
                args=[self.sequence.pk, self.session.pk],
            )
        )

        self.assertContains(
            response,
            reverse("session_generation", args=[self.session.pk]),
        )
        self.assertContains(response, "Générer avec l’IA")

    @override_settings(AI_GENERATION_ENABLED=True)
    def test_a_document_generates_the_session_outline(self):
        upload = SimpleUploadedFile(
            "cours.tex",
            "Cours sur les portes logiques.".encode("utf-8"),
        )
        with patch(
            "apps.authoring.views.sessions.generate_document",
            return_value=SESSION_DETAIL_PLAN,
        ) as generate:
            response = self.client.post(
                reverse("session_generation", args=[self.session.pk]),
                {"document": upload},
            )

        self.assertRedirects(
            response,
            reverse(
                "manage_session",
                args=[self.sequence.pk, self.session.pk],
            ),
            fetch_redirect_response=False,
        )
        self.assertEqual(self.session.phases.count(), 2)
        self.assertEqual(self.session.activities.get().title, "Conversion")
        args, kwargs = generate.call_args
        self.assertEqual(args[0], "session_detail")
        self.assertEqual(args[1], "Cours sur les portes logiques.")
        self.assertEqual(kwargs["name"], "Portes logiques")
        self.assertEqual(kwargs["objective"], "Objectif")
        self.assertIn("Séquence : Séquence de test", kwargs["context"])
        self.assertIn("Séance : Portes logiques", kwargs["context"])

    @override_settings(AI_GENERATION_ENABLED=True)
    def test_a_generation_error_is_shown_on_the_form(self):
        upload = SimpleUploadedFile(
            "cours.tex",
            "Cours sur les portes logiques.".encode("utf-8"),
        )
        with patch(
            "apps.authoring.views.sessions.generate_document",
            side_effect=GenerationError("Le service d'IA n'a pas répondu."),
        ):
            response = self.client.post(
                reverse("session_generation", args=[self.session.pk]),
                {"document": upload},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Le service d'IA n'a pas répondu.",
            response.context["form"].non_field_errors(),
        )
        self.assertFalse(self.session.phases.exists())

    def test_a_pdf_is_refused_before_calling_the_model(self):
        upload = SimpleUploadedFile(
            "cours.pdf", b"%PDF-1.4", content_type="application/pdf"
        )
        with patch(
            "apps.authoring.views.sessions.generate_document"
        ) as generate:
            response = self.client.post(
                reverse("session_generation", args=[self.session.pk]),
                {"document": upload},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn("document", response.context["form"].errors)
        generate.assert_not_called()
        self.assertFalse(self.session.phases.exists())

    def test_a_session_in_a_validated_sequence_is_not_reachable(self):
        sequence = self.make_sequence(status="VALIDEE")
        session = self.make_session(sequence, order=1)
        response = self.client.get(
            reverse("session_generation", args=[session.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_another_designers_session_is_not_reachable(self):
        sequence = self.make_sequence(creator=self.other_designer)
        session = self.make_session(sequence, order=1)
        response = self.client.get(
            reverse("session_generation", args=[session.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_teachers_cannot_open_the_session_generation(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("session_generation", args=[self.session.pk])
        )

        self.assertEqual(response.status_code, 403)


class SessionsGenerationTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(
            status="EN_COURS",
            objectives="Compter en binaire.",
        )
        self.existing_session = self.make_session(
            self.sequence,
            order=1,
            name="Portes logiques",
        )
        self.login(self.designer)

    def test_the_generation_page_offers_the_common_form(self):
        response = self.client.get(
            reverse("sessions_generation", args=[self.sequence.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Générer les séances")
        self.assertContains(response, 'id="id_document"')
        self.assertContains(response, "DeepSeek")
        self.assertContains(
            response,
            reverse("session_construction_guide", args=[self.sequence.pk]),
        )
        self.assertNotContains(response, "sessions_json")

    def test_the_advanced_guide_links_to_the_direct_generation(self):
        response = self.client.get(
            reverse("session_construction_guide", args=[self.sequence.pk])
        )

        self.assertContains(response, "Méthode avancée")
        self.assertContains(
            response,
            reverse("sessions_generation", args=[self.sequence.pk]),
        )

    def test_the_sequence_page_links_to_the_ai_generation(self):
        response = self.client.get(
            reverse("manage_sequence", args=[self.sequence.pk])
        )

        self.assertContains(
            response,
            reverse("sessions_generation", args=[self.sequence.pk]),
        )
        self.assertContains(response, "Générer avec l’IA")

    @override_settings(AI_GENERATION_ENABLED=True)
    def test_a_document_generates_sessions_after_the_existing_ones(self):
        upload = SimpleUploadedFile(
            "cours.tex",
            "Cours sur le binaire.".encode("utf-8"),
        )
        with patch(
            "apps.authoring.views.sequences.generate_document",
            return_value=SESSION_PLAN,
        ) as generate:
            response = self.client.post(
                reverse("sessions_generation", args=[self.sequence.pk]),
                {"document": upload},
            )

        self.assertRedirects(
            response,
            reverse("manage_sequence", args=[self.sequence.pk]),
            fetch_redirect_response=False,
        )
        self.sequence.refresh_from_db()
        self.assertTrue(self.sequence.has_unreviewed_changes)
        sessions = list(self.sequence.sessions.order_by("order"))
        self.assertEqual(
            [session.name for session in sessions],
            ["Portes logiques", "Séance ajoutée"],
        )
        self.assertEqual([session.order for session in sessions], [1, 2])
        args, kwargs = generate.call_args
        self.assertEqual(args[0], "sessions")
        self.assertEqual(args[1], "Cours sur le binaire.")
        self.assertIn("Séquence : Séquence de test", kwargs["context"])
        self.assertIn(
            "Objectifs de la séquence : Compter en binaire.",
            kwargs["context"],
        )
        self.assertIn("1. Portes logiques", kwargs["context"])

    def test_a_pdf_is_refused_before_calling_the_model(self):
        upload = SimpleUploadedFile(
            "cours.pdf",
            b"%PDF-1.4",
            content_type="application/pdf",
        )
        with patch(
            "apps.authoring.views.sequences.generate_document"
        ) as generate:
            response = self.client.post(
                reverse("sessions_generation", args=[self.sequence.pk]),
                {"document": upload},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn("document", response.context["form"].errors)
        generate.assert_not_called()
        self.assertEqual(self.sequence.sessions.count(), 1)

    @override_settings(AI_GENERATION_ENABLED=True)
    def test_a_generation_error_is_shown_on_the_form(self):
        upload = SimpleUploadedFile(
            "cours.tex",
            "Cours sur le binaire.".encode("utf-8"),
        )
        with patch(
            "apps.authoring.views.sequences.generate_document",
            side_effect=GenerationError("Le service d'IA n'a pas répondu."),
        ):
            response = self.client.post(
                reverse("sessions_generation", args=[self.sequence.pk]),
                {"document": upload},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Le service d'IA n'a pas répondu.",
            response.context["form"].non_field_errors(),
        )
        self.assertEqual(self.sequence.sessions.count(), 1)

    @override_settings(AI_GENERATION_ENABLED=False)
    def test_the_closed_flag_reports_without_creating_sessions(self):
        upload = SimpleUploadedFile(
            "cours.tex",
            "Cours sur le binaire.".encode("utf-8"),
        )
        response = self.client.post(
            reverse("sessions_generation", args=[self.sequence.pk]),
            {"document": upload},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "La génération par IA est désactivée.")
        self.assertEqual(self.sequence.sessions.count(), 1)

    def test_a_validated_sequence_is_not_reachable(self):
        sequence = self.make_sequence(status="VALIDEE")
        response = self.client.get(
            reverse("sessions_generation", args=[sequence.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_another_designers_sequence_is_not_reachable(self):
        sequence = self.make_sequence(creator=self.other_designer)
        response = self.client.get(
            reverse("sessions_generation", args=[sequence.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_teachers_cannot_open_the_sequence_generation(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("sessions_generation", args=[self.sequence.pk])
        )

        self.assertEqual(response.status_code, 403)


class ActivityGenerationTests(RevisetechTestCase):
    QUIZ_PLAN = {
        "schema_version": 1,
        "title": "Quiz binaire",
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

    CHALLENGE_PLAN = {
        "schema_version": 1,
        "title": "Défi de conversion",
        "type": "EXERCISE",
        "is_challenge": True,
        "difficulty": 2,
        "objective": "Mobiliser la conversion.",
        "content": "Convertir 101 en décimal.",
    }

    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(
            status="EN_COURS",
            objectives="Compter en binaire.",
        )
        self.session = self.make_session(
            self.sequence,
            order=1,
            name="Portes logiques",
        )
        self.login(self.designer)

    def test_the_generation_page_offers_the_common_form(self):
        response = self.client.get(
            reverse("activity_generation", args=[self.session.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Générer une activité")
        self.assertContains(response, 'id="id_document"')
        self.assertContains(response, "DeepSeek")
        self.assertNotContains(response, "activity_json")

    def test_the_session_modal_links_to_the_ai_generation(self):
        response = self.client.get(
            reverse(
                "manage_session",
                args=[self.sequence.pk, self.session.pk],
            )
        )

        self.assertContains(
            response,
            reverse("activity_generation", args=[self.session.pk]),
        )

    @override_settings(AI_GENERATION_ENABLED=True)
    def test_a_document_generates_a_quiz_with_its_questions(self):
        upload = SimpleUploadedFile(
            "cours.tex",
            "Cours sur le binaire.".encode("utf-8"),
        )
        with patch(
            "apps.authoring.views.sessions.generate_document",
            return_value=self.QUIZ_PLAN,
        ) as generate:
            response = self.client.post(
                reverse("activity_generation", args=[self.session.pk]),
                {"document": upload},
            )

        activity = Activity.objects.get(title="Quiz binaire")
        self.assertRedirects(
            response,
            reverse("manage_quiz_questions", args=[activity.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(activity.creator, self.designer)
        self.assertEqual(activity.activity_type, "QUIZ")
        self.assertEqual(list(activity.sessions.all()), [self.session])
        question = activity.questions.get()
        self.assertEqual(question.text, "Combien vaut 101 en décimal ?")
        self.assertEqual(
            list(question.choices.values_list("text", "is_correct")),
            [("5", True), ("7", False)],
        )
        self.sequence.refresh_from_db()
        self.assertTrue(self.sequence.has_unreviewed_changes)
        args, kwargs = generate.call_args
        self.assertEqual(args[0], "activity")
        self.assertEqual(args[1], "Cours sur le binaire.")
        self.assertIn("Séquence : Séquence de test", kwargs["context"])
        self.assertIn("Séance : Portes logiques", kwargs["context"])

    @override_settings(AI_GENERATION_ENABLED=True)
    def test_a_generated_challenge_keeps_its_difficulty_and_objective(self):
        upload = SimpleUploadedFile(
            "cours.tex",
            "Cours sur le binaire.".encode("utf-8"),
        )
        with patch(
            "apps.authoring.views.sessions.generate_document",
            return_value=self.CHALLENGE_PLAN,
        ):
            self.client.post(
                reverse("activity_generation", args=[self.session.pk]),
                {"document": upload},
            )

        activity = Activity.objects.get(title="Défi de conversion")
        self.assertTrue(activity.is_challenge)
        self.assertEqual(activity.difficulty, 2)
        self.assertEqual(activity.objective, "Mobiliser la conversion.")
        self.assertEqual(activity.content, "Convertir 101 en décimal.")
        self.assertFalse(activity.questions.exists())

    def test_a_pdf_is_refused_before_calling_the_model(self):
        upload = SimpleUploadedFile(
            "cours.pdf",
            b"%PDF-1.4",
            content_type="application/pdf",
        )
        with patch(
            "apps.authoring.views.sessions.generate_document"
        ) as generate:
            response = self.client.post(
                reverse("activity_generation", args=[self.session.pk]),
                {"document": upload},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn("document", response.context["form"].errors)
        generate.assert_not_called()
        self.assertFalse(Activity.objects.exists())

    @override_settings(AI_GENERATION_ENABLED=True)
    def test_a_generation_error_is_shown_on_the_form(self):
        upload = SimpleUploadedFile(
            "cours.tex",
            "Cours sur le binaire.".encode("utf-8"),
        )
        with patch(
            "apps.authoring.views.sessions.generate_document",
            side_effect=GenerationError("Le service d'IA n'a pas répondu."),
        ):
            response = self.client.post(
                reverse("activity_generation", args=[self.session.pk]),
                {"document": upload},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Le service d'IA n'a pas répondu.",
            response.context["form"].non_field_errors(),
        )
        self.assertFalse(Activity.objects.exists())

    @override_settings(AI_GENERATION_ENABLED=False)
    def test_the_closed_flag_reports_without_creating_an_activity(self):
        upload = SimpleUploadedFile(
            "cours.tex",
            "Cours sur le binaire.".encode("utf-8"),
        )
        response = self.client.post(
            reverse("activity_generation", args=[self.session.pk]),
            {"document": upload},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "La génération par IA est désactivée.")
        self.assertFalse(Activity.objects.exists())

    def test_a_session_in_a_validated_sequence_is_not_reachable(self):
        sequence = self.make_sequence(status="VALIDEE")
        session = self.make_session(sequence, order=1)
        response = self.client.get(
            reverse("activity_generation", args=[session.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_another_designers_session_is_not_reachable(self):
        sequence = self.make_sequence(creator=self.other_designer)
        session = self.make_session(sequence, order=1)
        response = self.client.get(
            reverse("activity_generation", args=[session.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_teachers_cannot_open_the_activity_generation(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("activity_generation", args=[self.session.pk])
        )

        self.assertEqual(response.status_code, 403)


class AiModalAccessTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(status="EN_COURS")
        self.session = self.make_session(self.sequence, order=1)
        self.login(self.designer)

    def test_the_new_sequence_modal_has_one_ai_access_and_the_warning(self):
        response = self.client.get(reverse("designer_dashboard"))
        content = response.content.decode()

        self.assertEqual(
            content.count(f'href="{reverse("sequence_generation")}"'),
            1,
        )
        self.assertContains(response, "Le document est envoyé à DeepSeek")
        self.assertContains(
            response,
            "n’y mettez aucune donnée personnelle d’élève",
        )

    def test_the_new_session_modal_has_one_ai_access_and_the_warning(self):
        response = self.client.get(
            reverse("manage_sequence", args=[self.sequence.pk])
        )
        content = response.content.decode()

        self.assertEqual(
            content.count(
                f'href="{reverse("sessions_generation", args=[self.sequence.pk])}"'
            ),
            1,
        )
        self.assertContains(response, "Le document est envoyé à DeepSeek")
        self.assertContains(
            response,
            reverse("session_construction_guide", args=[self.sequence.pk]),
        )

    def test_the_new_activity_modal_has_one_ai_access_and_the_warning(self):
        response = self.client.get(
            reverse(
                "manage_session",
                args=[self.sequence.pk, self.session.pk],
            )
        )
        content = response.content.decode()

        self.assertEqual(
            content.count(
                f'href="{reverse("activity_generation", args=[self.session.pk])}"'
            ),
            1,
        )
        self.assertContains(response, "Le document est envoyé à DeepSeek")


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
        self.sequence = self.make_sequence(status="EN_COURS")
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
        sequence = self.make_sequence(status="VALIDEE")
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


class SequenceAutosaveTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(status="EN_COURS")
        self.login(self.designer)

    def test_autosave_saves_all_characteristics(self):
        response = self.client.post(
            reverse("save_sequence_characteristics", args=[self.sequence.pk]),
            {
                "tags": "binaire, logique",
                "objectives": "Compter en binaire.",
                "modalities": "Deux séances en début d'année.",
                "credits": "2",
                "points": "50",
                "challenge_level3_points": "5",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"saved": True})
        self.sequence.refresh_from_db()
        self.assertEqual(self.sequence.tags, "binaire, logique")
        self.assertEqual(self.sequence.objectives, "Compter en binaire.")
        self.assertEqual(
            self.sequence.modalities,
            "Deux séances en début d'année.",
        )
        self.assertEqual(self.sequence.credits, 2)
        self.assertEqual(self.sequence.points, 50)
        self.assertEqual(self.sequence.challenge_level3_points, 5)

    def test_autosave_accepts_partial_empty_values(self):
        response = self.client.post(
            reverse("save_sequence_characteristics", args=[self.sequence.pk]),
            {"tags": "binaire", "objectives": "", "modalities": ""},
        )

        self.assertEqual(response.status_code, 200)
        self.sequence.refresh_from_db()
        self.assertEqual(self.sequence.tags, "binaire")
        self.assertFalse(self.sequence.objectives)
        self.assertFalse(self.sequence.modalities)

    def test_autosave_reports_a_too_long_tag(self):
        response = self.client.post(
            reverse("save_sequence_characteristics", args=[self.sequence.pk]),
            {"tags": "a" * 256, "objectives": "", "modalities": ""},
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("errors", response.json())
        self.sequence.refresh_from_db()
        self.assertEqual(self.sequence.tags, "")

    def test_another_designers_sequence_is_not_reachable(self):
        self.login(self.other_designer)
        response = self.client.post(
            reverse("save_sequence_characteristics", args=[self.sequence.pk]),
            {"tags": "x", "objectives": "", "modalities": ""},
        )

        self.assertEqual(response.status_code, 404)

    def test_a_validated_sequence_is_not_reachable(self):
        sequence = self.make_sequence(status="VALIDEE")
        response = self.client.post(
            reverse("save_sequence_characteristics", args=[sequence.pk]),
            {"tags": "x", "objectives": "", "modalities": ""},
        )

        self.assertEqual(response.status_code, 404)

    def test_teachers_cannot_open_the_autosave(self):
        self.login(self.teacher)
        response = self.client.post(
            reverse("save_sequence_characteristics", args=[self.sequence.pk]),
            {"tags": "x", "objectives": "", "modalities": ""},
        )

        self.assertEqual(response.status_code, 403)

    def test_autosave_only_accepts_post(self):
        response = self.client.get(
            reverse("save_sequence_characteristics", args=[self.sequence.pk])
        )

        self.assertEqual(response.status_code, 405)

    def test_the_sequence_page_exposes_the_autosave_url(self):
        response = self.client.get(
            reverse("manage_sequence", args=[self.sequence.pk])
        )

        self.assertContains(
            response,
            reverse("save_sequence_characteristics", args=[self.sequence.pk]),
        )
        self.assertContains(response, "sequence_autosave.js")

    def test_submitting_the_sequence_saves_the_characteristics(self):
        session = self.make_session(self.sequence, order=1)
        activity = Activity.objects.create(
            title="Cours",
            activity_type="COURSE",
        )
        activity.sessions.add(session)
        response = self.client.post(
            reverse("manage_sequence", args=[self.sequence.pk]),
            {
                "tags": "binaire",
                "objectives": "Compter en binaire.",
                "modalities": "Deux séances.",
                "credits": "1",
                "points": "100",
                "challenge_level3_points": "3",
                "submit_sequence": "1",
            },
        )

        self.sequence.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.sequence.status, "SOUMISE")
        self.assertEqual(self.sequence.tags, "binaire")
        self.assertEqual(self.sequence.objectives, "Compter en binaire.")
        self.assertEqual(self.sequence.modalities, "Deux séances.")


class QuizQuestionEditingTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(status="EN_COURS")
        self.session = self.make_session(self.sequence, order=1)
        self.quiz = self.make_quiz(self.session, questions=0)
        self.login(self.designer)

    def test_the_question_list_links_to_editing(self):
        question = Question.objects.create(
            activity=self.quiz,
            text="Question",
            order=1,
        )

        response = self.client.get(
            reverse("manage_quiz_questions", args=[self.quiz.id])
        )

        self.assertContains(
            response,
            reverse("edit_question", args=[question.id]),
        )

    def test_the_edit_page_prefills_the_order_words(self):
        question = Question.objects.create(
            activity=self.quiz,
            text="Remets la phrase.",
            order=1,
            question_type="ORDER_WORDS",
            payload={"words": ["le", "chat", "dort"]},
        )

        response = self.client.get(
            reverse("edit_question", args=[question.id])
        )

        self.assertContains(response, "le, chat, dort")

    def test_editing_a_choice_question_keeps_its_choices(self):
        question = Question.objects.create(
            activity=self.quiz,
            text="Ancienne question",
            order=1,
        )
        Choice.objects.create(question=question, text="5", is_correct=True)
        Choice.objects.create(question=question, text="3", is_correct=False)

        response = self.client.post(
            reverse("edit_question", args=[question.id]),
            {
                "text": "Nouvelle question",
                "order": 2,
                "question_type": "CHOICE",
            },
        )

        self.assertEqual(response.status_code, 302)
        question.refresh_from_db()
        self.assertEqual(question.text, "Nouvelle question")
        self.assertEqual(question.order, 2)
        self.assertEqual(question.choices.count(), 2)

    def test_editing_an_order_words_question_updates_its_payload(self):
        question = Question.objects.create(
            activity=self.quiz,
            text="Remets la phrase.",
            order=1,
            question_type="ORDER_WORDS",
            payload={"words": ["le", "chat", "dort"]},
        )

        response = self.client.post(
            reverse("edit_question", args=[question.id]),
            {
                "text": "Remets la phrase.",
                "order": 1,
                "question_type": "ORDER_WORDS",
                "order_words": "le, chien, dort",
            },
        )

        self.assertEqual(response.status_code, 302)
        question.refresh_from_db()
        self.assertEqual(
            question.payload,
            {"words": ["le", "chien", "dort"]},
        )

    def test_editing_a_fill_blank_question_updates_its_answers(self):
        question = Question.objects.create(
            activity=self.quiz,
            text="Le ___ dort sur le ___.",
            order=1,
            question_type="FILL_BLANK",
            payload={"answers": ["chat", "canapé"]},
        )

        response = self.client.post(
            reverse("edit_question", args=[question.id]),
            {
                "text": "Le ___ dort sur le ___.",
                "order": 1,
                "question_type": "FILL_BLANK",
                "fill_answers": "chien | tapis",
            },
        )

        self.assertEqual(response.status_code, 302)
        question.refresh_from_db()
        self.assertEqual(
            question.payload,
            {"answers": ["chien", "tapis"]},
        )

    def test_editing_a_question_to_another_type_removes_its_choices(self):
        question = Question.objects.create(
            activity=self.quiz,
            text="Ancienne question",
            order=1,
        )
        Choice.objects.create(question=question, text="5", is_correct=True)

        response = self.client.post(
            reverse("edit_question", args=[question.id]),
            {
                "text": "Le ___ dort.",
                "order": 1,
                "question_type": "FILL_BLANK",
                "fill_answers": "chat",
            },
        )

        self.assertEqual(response.status_code, 302)
        question.refresh_from_db()
        self.assertEqual(question.question_type, "FILL_BLANK")
        self.assertEqual(question.payload, {"answers": ["chat"]})
        self.assertFalse(question.choices.exists())

    def test_editing_a_question_of_a_validated_activity_is_refused(self):
        validated = self.make_sequence(status="VALIDEE")
        session = self.make_session(validated, order=1)
        quiz = self.make_quiz(session, questions=0)
        question = Question.objects.create(
            activity=quiz,
            text="Question",
            order=1,
        )

        response = self.client.post(
            reverse("edit_question", args=[question.id]),
            {
                "text": "Modifiée",
                "order": 1,
                "question_type": "CHOICE",
            },
        )

        self.assertEqual(response.status_code, 302)
        question.refresh_from_db()
        self.assertEqual(question.text, "Question")

    def test_the_activity_page_links_to_the_questions(self):
        response = self.client.get(
            reverse("edit_activity", args=[self.quiz.id])
        )

        self.assertContains(
            response,
            reverse("manage_quiz_questions", args=[self.quiz.id]),
        )
        self.assertContains(response, "Gérer les questions")