"""Designer workshop: sequences, sessions, quizzes, activity proposals."""

import json
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from ai_services.services import GENERATION_MAX_TOKENS, GenerationError
from apps.authoring.generation import generate_document
from apps.authoring.prompts import prompt_text
from apps.pedagogy.models import Activity, Sequence
from apps.testing import RevisetechTestCase

from .helpers import SEQUENCE_PLAN, StubDeepSeekService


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

    @override_settings(AI_GENERATION_ENABLED=True)
    def test_a_sequence_is_generated_as_a_complete_document(self):
        plan = {
            "schema_version": 1,
            "sequence": {"name": "Binaire"},
            "sessions": [
                {
                    "name": "Découverte",
                    "phases": [
                        {
                            "name": "Cours",
                            "instructions": "Lire.",
                            "activity": {
                                "type": "COURSE",
                                "title": "Le binaire",
                                "content": "On compte en base 2.",
                            },
                        }
                    ],
                }
            ],
        }
        service = StubDeepSeekService(json.dumps(plan))
        data = generate_document("sequence", "Support binaire.", service=service)

        self.assertEqual(data, plan)
        system = service.calls[0][0]
        self.assertIn(prompt_text("sequence"), system)
        self.assertIn('"sessions"', system)

    @override_settings(AI_GENERATION_ENABLED=True)
    def test_a_plan_only_sequence_is_refused(self):
        service = StubDeepSeekService(json.dumps(SEQUENCE_PLAN))
        with self.assertRaises(GenerationError):
            generate_document("sequence", "Support binaire.", service=service)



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
        complete_plan = {
            "schema_version": 1,
            "sequence": {
                "name": "Binaire",
                "objectives": "Compter en binaire.",
            },
            "sessions": [
                {
                    "name": "Découverte",
                    "phases": [
                        {
                            "name": "Cours",
                            "instructions": "Lire la page.",
                            "activity": {
                                "type": "COURSE",
                                "title": "Le binaire",
                                "content": "On compte en base 2.",
                            },
                        }
                    ],
                },
                {
                    "name": "Travaux pratiques",
                    "phases": [
                        {
                            "name": "Pratique",
                            "instructions": "Convertir.",
                            "activity": {
                                "type": "EXERCISE",
                                "title": "Conversion",
                                "content": "Convertir 5 en binaire.",
                            },
                        }
                    ],
                },
            ],
        }
        with patch(
            "apps.authoring.views.sequences.generate_document",
            return_value=complete_plan,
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
        self.assertEqual(sequence.status, "DRAFT")
        self.assertEqual(sequence.sessions.count(), 2)
        self.assertEqual(
            Activity.objects.filter(
                session_activities__session__sequence=sequence
            ).count(),
            2,
        )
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
            status="DRAFT",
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
        sequence = self.make_sequence(status="VALIDATED")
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

