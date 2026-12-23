"""Espace enseignant : classes, préparation des séances, suivi des élèves."""

from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from ai_services.services import GenerationError
from apps.authoring.models import ActivityProposal
from apps.classroom.models import (
    Classe,
)
from apps.pedagogy.models import Activity, SessionActivity
from apps.testing import RevisetechTestCase


class ActivityBankImportTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence, self.session, self.quiz = self.make_published_quiz()
        self.second_classe = Classe.objects.create(
            name="Terminale Z", level="Terminale", specialty="STI2D", main_teacher=self.teacher
        )
        self.second_classe.sequences.add(self.sequence)
        self.login(self.teacher)

    def test_the_imported_activity_goes_to_the_chosen_class(self):
        response = self.client.post(
            reverse("import_global_activity", args=[self.quiz.id]),
            {
                "class_id": self.second_classe.id,
                "session_id": self.session.id,
            },
        )

        local = Activity.objects.get(is_local=True, title__startswith=self.quiz.title)
        self.assertEqual((local.classe, local.creator), (self.second_classe, self.teacher))
        self.assertEqual(local.cloned_from, self.quiz)
        self.assertTrue(
            SessionActivity.objects.filter(
                session=self.session, activity=local, is_validated=True
            ).exists()
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response["Location"],
            reverse("prepare_session", args=[self.second_classe.id, self.session.id]),
        )

    def test_the_imported_activity_goes_to_the_chosen_session(self):
        target_session = self.make_session(
            self.sequence,
            order=2,
            name="Séance cible",
            is_validated=True,
        )

        response = self.client.post(
            reverse("import_global_activity", args=[self.quiz.id]),
            {"class_id": self.classe.id, "session_id": target_session.id},
        )

        local = Activity.objects.get(is_local=True, title__startswith=self.quiz.title)
        self.assertTrue(
            SessionActivity.objects.filter(
                session=target_session,
                activity=local,
                is_validated=True,
            ).exists()
        )
        self.assertFalse(
            SessionActivity.objects.filter(
                session=self.session,
                activity=local,
            ).exists()
        )
        self.assertEqual(
            response["Location"],
            reverse("prepare_session", args=[self.classe.id, target_session.id]),
        )

    def test_a_quiz_is_imported_into_the_chosen_session_and_prepared(self):
        quiz = Activity.objects.create(
            title="Quiz cible",
            activity_type="QUIZ",
        )
        quiz.sessions.add(self.session)
        SessionActivity.objects.filter(
            session=self.session,
            activity=quiz,
        ).update(is_validated=True)
        target_session = self.make_session(
            self.sequence,
            order=2,
            name="Séance quiz",
            is_validated=True,
        )

        response = self.client.post(
            reverse("import_global_activity", args=[quiz.id]),
            {"class_id": self.classe.id, "session_id": target_session.id},
        )

        local = Activity.objects.get(
            is_local=True,
            title__startswith="Quiz cible",
        )
        self.assertEqual(local.activity_type, "QUIZ")
        self.assertTrue(
            SessionActivity.objects.filter(
                session=target_session,
                activity=local,
                is_validated=True,
            ).exists()
        )
        self.assertFalse(
            SessionActivity.objects.filter(
                session=self.session,
                activity=local,
            ).exists()
        )
        self.assertEqual(
            response["Location"],
            reverse("prepare_session", args=[self.classe.id, target_session.id]),
        )

        prepare = self.client.get(
            reverse("prepare_session", args=[self.classe.id, target_session.id])
        )
        self.assertContains(prepare, "Quiz cible")
        self.assertIn(local, list(prepare.context["all_activities"]))

    def test_a_missing_class_is_refused(self):
        response = self.client.post(reverse("import_global_activity", args=[self.quiz.id]))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("teacher:activity_bank"))
        self.assertFalse(Activity.objects.filter(is_local=True).exists())

    def test_another_teachers_class_is_refused(self):
        foreign = Classe.objects.create(
            name="Classe voisine", level="Première", specialty="STI2D",
            main_teacher=self.other_teacher,
        )

        response = self.client.post(
            reverse("import_global_activity", args=[self.quiz.id]),
            {"class_id": foreign.id, "session_id": self.session.id},
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(Activity.objects.filter(is_local=True).exists())

    def test_a_class_without_the_sequence_is_refused(self):
        third = Classe.objects.create(
            name="Sans séquence", level="Seconde", specialty="SNT", main_teacher=self.teacher
        )

        response = self.client.post(
            reverse("import_global_activity", args=[self.quiz.id]),
            {"class_id": third.id, "session_id": self.session.id},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("teacher:activity_bank"))
        self.assertFalse(Activity.objects.filter(is_local=True).exists())

    def test_the_bank_lists_the_teachers_classes_in_the_form(self):
        shared = Activity.objects.create(
            title="Activité partagée", activity_type="COURSE", is_local=False
        )
        ActivityProposal.objects.create(
            activity=shared, teacher=self.teacher, status="ACCEPTED"
        )

        response = self.client.get(reverse("teacher:activity_bank"))

        self.assertEqual(
            list(response.context["classes"]), [self.classe, self.second_classe]
        )
        self.assertContains(response, 'name="class_id"')
        self.assertContains(response, self.second_classe.name)

    def test_a_missing_session_is_refused(self):
        response = self.client.post(
            reverse("import_global_activity", args=[self.quiz.id]),
            {"class_id": self.classe.id},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("teacher:activity_bank"))
        self.assertFalse(Activity.objects.filter(is_local=True).exists())



class LocalActivityGenerationTests(RevisetechTestCase):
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

    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(
            status="VALIDEE",
            objectives="Compter en binaire.",
        )
        self.classe.sequences.add(self.sequence)
        self.session = self.make_session(
            self.sequence,
            order=1,
            name="Portes logiques",
        )
        self.login(self.teacher)

    def test_the_create_page_links_to_the_ai_generation(self):
        response = self.client.get(
            reverse(
                "create_local_activity",
                args=[self.classe.pk, self.session.pk],
            )
        )

        self.assertContains(
            response,
            reverse(
                "local_activity_generation",
                args=[self.classe.pk, self.session.pk],
            ),
        )
        self.assertContains(response, "Générer avec l’IA")

    def test_the_generation_page_offers_the_common_form(self):
        response = self.client.get(
            reverse(
                "local_activity_generation",
                args=[self.classe.pk, self.session.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Générer une activité locale")
        self.assertContains(response, 'id="id_document"')
        self.assertContains(response, "DeepSeek")
        self.assertNotContains(response, "generated_questions")

    @override_settings(AI_GENERATION_ENABLED=True)
    def test_a_document_prefills_the_form_without_saving_an_activity(self):
        upload = SimpleUploadedFile(
            "cours.tex",
            "Cours sur le binaire.".encode("utf-8"),
        )
        with patch(
            "apps.classroom.views.activities.generate_document",
            return_value=self.QUIZ_PLAN,
        ) as generate:
            response = self.client.post(
                reverse(
                    "local_activity_generation",
                    args=[self.classe.pk, self.session.pk],
                ),
                {"document": upload},
            )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Activity.objects.exists())
        form = response.context["form"]
        self.assertEqual(form.initial["title"], "Quiz binaire")
        self.assertEqual(form.initial["activity_type"], "QUIZ")
        self.assertContains(response, 'value="Quiz binaire"')
        self.assertContains(response, "Questions générées")
        self.assertContains(response, "Combien vaut 101 en décimal ?")
        self.assertContains(response, 'name="generated_questions"')
        args, kwargs = generate.call_args
        self.assertEqual(args[0], "activity")
        self.assertEqual(args[1], "Cours sur le binaire.")
        self.assertIn("Classe : 6ème A", kwargs["context"])
        self.assertIn("Séance : Portes logiques", kwargs["context"])

    @override_settings(AI_GENERATION_ENABLED=True)
    def test_saving_the_prefilled_form_creates_the_activity_and_questions(self):
        upload = SimpleUploadedFile(
            "cours.tex",
            "Cours sur le binaire.".encode("utf-8"),
        )
        with patch(
            "apps.classroom.views.activities.generate_document",
            return_value=self.QUIZ_PLAN,
        ):
            generated = self.client.post(
                reverse(
                    "local_activity_generation",
                    args=[self.classe.pk, self.session.pk],
                ),
                {"document": upload},
            )

        response = self.client.post(
            reverse(
                "create_local_activity",
                args=[self.classe.pk, self.session.pk],
            ),
            {
                "title": "Quiz binaire modifié",
                "activity_type": "QUIZ",
                "content": "",
                "external_url": "",
                "generated_questions": generated.context[
                    "generated_questions_json"
                ],
            },
        )

        self.assertEqual(response.status_code, 302)
        activity = Activity.objects.get(title="Quiz binaire modifié")
        self.assertTrue(activity.is_local)
        self.assertEqual((activity.classe, activity.creator), (self.classe, self.teacher))
        question = activity.questions.get()
        self.assertEqual(question.text, "Combien vaut 101 en décimal ?")
        self.assertEqual(
            list(question.choices.values_list("text", "is_correct")),
            [("5", True), ("7", False)],
        )
        self.assertTrue(
            SessionActivity.objects.filter(
                session=self.session,
                activity=activity,
                is_validated=True,
            ).exists()
        )

    def test_a_pdf_is_refused_before_calling_the_model(self):
        upload = SimpleUploadedFile(
            "cours.pdf",
            b"%PDF-1.4",
            content_type="application/pdf",
        )
        with patch(
            "apps.classroom.views.activities.generate_document"
        ) as generate:
            response = self.client.post(
                reverse(
                    "local_activity_generation",
                    args=[self.classe.pk, self.session.pk],
                ),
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
            "apps.classroom.views.activities.generate_document",
            side_effect=GenerationError("Le service d'IA n'a pas répondu."),
        ):
            response = self.client.post(
                reverse(
                    "local_activity_generation",
                    args=[self.classe.pk, self.session.pk],
                ),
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
            reverse(
                "local_activity_generation",
                args=[self.classe.pk, self.session.pk],
            ),
            {"document": upload},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "La génération par IA est désactivée.")
        self.assertFalse(Activity.objects.exists())

    def test_another_teachers_class_is_refused(self):
        self.login(self.other_teacher)
        response = self.client.get(
            reverse(
                "local_activity_generation",
                args=[self.classe.pk, self.session.pk],
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_a_session_outside_the_class_is_refused(self):
        other_sequence = self.make_sequence(status="VALIDEE")
        other_session = self.make_session(other_sequence, order=1)
        response = self.client.get(
            reverse(
                "local_activity_generation",
                args=[self.classe.pk, other_session.pk],
            )
        )

        self.assertEqual(response.status_code, 404)
