"""Atelier du concepteur : séquences, séances, quiz, propositions d'activités."""

from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from ai_services.services import GenerationError
from apps.testing import RevisetechTestCase

from .helpers import SESSION_DETAIL_PLAN, SESSION_PLAN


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

