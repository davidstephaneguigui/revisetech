"""Accueil commun, aide, statistiques générales et réglages de sécurité."""

import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase
from django.urls import reverse

from apps.classroom.models import SessionCompletion
from apps.learning.models import Result
from apps.testing import RevisetechTestCase


class DashboardHomeTests(RevisetechTestCase):
    def test_each_role_gets_its_own_dashboard(self):
        expected = {
            "teacher": "Enseignant",
            "designer": "Concepteur",
            "regulator": "Régulateur",
        }
        for attribute, role in expected.items():
            with self.subTest(role=role):
                self.login(getattr(self, attribute))
                # On vérifie qu'on a bien la page (200) et le bon rôle
                response = self.client.get(reverse("dashboard_home"))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["role"], role)
    def test_student_is_sent_to_the_student_home(self):
            self.login(self.student)
            response = self.client.get(reverse("dashboard_home"))
            self.assertRedirects(response, reverse("student_home"))

    def test_anonymous_user_is_sent_to_login(self):
            response = self.client.get(reverse("dashboard_home"))
            self.assertEqual(response.status_code, 302)
            self.assertIn(reverse("login"), response.url)

    def test_designer_counters_only_count_own_sequences(self):
            self.make_sequence(status="EN_COURS")
            self.make_sequence(status="VALIDEE")
            self.make_sequence(status="VALIDEE", creator=self.other_designer)
            self.login(self.designer)

            # On ajoute follow=True pour suivre la redirection et récupérer le contexte du vrai dashboard
            response = self.client.get(reverse("dashboard_home"), follow=True)
            self.assertEqual(response.context["intentions_count"], 1)
            self.assertEqual(response.context["published_count"], 1)

    def test_teacher_counters_only_count_own_classes(self):
            self.login(self.teacher)
            context = self.client.get(reverse("dashboard_home")).context
            self.assertEqual((context["classes_count"], context["students_count"]), (1, 1))
            self.login(self.other_teacher)
            context = self.client.get(reverse("dashboard_home")).context
            self.assertEqual((context["classes_count"], context["students_count"]), (0, 0))

    def test_help_page_adapts_to_the_role(self):
            for user, role in ((self.student, "Élève"), (self.regulator2, "Régulateur")):
                with self.subTest(role=role):
                    self.login(user)
                    response = self.client.get(reverse("help_page"))
                    self.assertEqual(response.context["role"], role)

    def test_the_burger_offers_the_student_space_to_a_teacher(self):
        self.login(self.teacher)
        response = self.client.get(reverse("dashboard_home"))
        self.assertContains(response, reverse("student_home"))


class SpaceHomeTests(RevisetechTestCase):
    """Chaque accueil d'espace ouvre les pages de son espace."""

    def test_the_designer_home_opens_the_catalogue(self):
        self.login(self.designer)
        response = self.client.get(reverse("designer_dashboard"))
        self.assertContains(
            response,
            f'href="{reverse("catalogue_index")}" class="btn btn-outline-primary rounded-pill px-3"',
        )

    def test_the_teacher_home_opens_the_teacher_catalogue(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher_dashboard"))
        self.assertContains(
            response,
            f'href="{reverse("teacher_catalogue_index")}" class="btn btn-outline-primary rounded-pill px-3"',
        )

    def test_the_regulator_home_opens_publication(self):
        self.login(self.regulator2)
        response = self.client.get(reverse("regulator_dashboard"))
        self.assertContains(
            response,
            f'href="{reverse("regulator_publishing_dashboard")}" class="btn btn-outline-primary rounded-pill px-3"',
        )


class GlobalStatisticsTests(RevisetechTestCase):
    def test_regulator_sees_the_statistics(self):
        _, _, quiz = self.make_published_quiz()
        Result.objects.create(student=self.student, activity=quiz, score=1, max_score=2)
        self.login(self.regulator2)
        response = self.client.get(reverse("apprenticeship_stats"), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_results"], 1)
        self.assertEqual(response.context["active_students"], 1)

    def test_students_and_teachers_do_not_see_the_statistics(self):
        for user in (self.student, self.teacher):
            with self.subTest(user=user.username):
                self.login(user)
                response = self.client.get(reverse("apprenticeship_stats"))
                self.assertNotEqual(response.status_code, 200)


class VisibilitySnapshotTests(RevisetechTestCase):
    def make_snapshot(self, directory):
        path = Path(directory) / "reference.json"
        call_command("visibility_snapshot", "--output", str(path), stdout=StringIO())
        return path, json.loads(path.read_text(encoding="utf-8"))

    def test_snapshot_records_sequences_activities_and_access(self):
        """La photo contient la liste, les activités par séquence et le guichet."""
        sequence, _, quiz = self.make_published_quiz()

        with TemporaryDirectory() as directory:
            _, snapshot = self.make_snapshot(directory)

        student = snapshot["student"]
        self.assertEqual(snapshot["schema"], 1)
        self.assertEqual(snapshot["personas"]["student"], self.student.pk)
        self.assertEqual(student["sequences"], [sequence.id])
        self.assertEqual(student["activities"], {str(sequence.id): [quiz.id]})
        self.assertTrue(student["access"][str(quiz.id)])
        self.assertEqual(student["progression"]["total_sequences"], 1)

    def test_snapshot_covers_every_role(self):
        """Les cinq colonnes du tableau de visibilité sont photographiées."""
        sequence, _, _ = self.make_published_quiz()

        with TemporaryDirectory() as directory:
            _, snapshot = self.make_snapshot(directory)

        self.assertEqual(
            sorted(snapshot["personas"]),
            ["designer", "other_designer", "regulator", "student", "teacher"],
        )
        self.assertNotEqual(
            snapshot["personas"]["designer"],
            snapshot["personas"]["other_designer"],
        )
        self.assertIn(sequence.id, snapshot["designer"]["mine"])
        self.assertIn(
            sequence.id, snapshot["teacher"]["classes"][0]["assigned_sequences"]
        )
        self.assertIn(sequence.id, snapshot["regulator"]["published"])

    def test_compare_succeeds_when_nothing_changed(self):
        """Relancer la comparaison sur sa propre photo ne signale rien."""
        self.make_published_quiz()

        with TemporaryDirectory() as directory:
            path, _ = self.make_snapshot(directory)
            stdout = StringIO()
            call_command("visibility_snapshot", "--compare", str(path), stdout=stdout)

        self.assertIn("Visibilité identique", stdout.getvalue())

    def test_compare_fails_when_an_activity_disappears(self):
        """Retirer une séance du programme fait échouer la comparaison."""
        _, session, _ = self.make_published_quiz()

        with TemporaryDirectory() as directory:
            path, _ = self.make_snapshot(directory)
            SessionCompletion.objects.filter(
                classe=self.classe, session=session
            ).update(is_included=False)

            with self.assertRaises(CommandError) as caught:
                call_command(
                    "visibility_snapshot",
                    "--compare",
                    str(path),
                    stdout=StringIO(),
                    stderr=StringIO(),
                )

        self.assertIn("La visibilité a changé", str(caught.exception))

    def test_default_persona_is_the_student_with_the_most_results(self):
        """Sans --student, on choisit l'élève au parcours le plus riche."""
        _, _, quiz = self.make_published_quiz()
        Result.objects.create(student=self.outsider, activity=quiz, score=1, max_score=1)

        with TemporaryDirectory() as directory:
            path, snapshot = self.make_snapshot(directory)

        self.assertEqual(snapshot["personas"]["student"], self.outsider.pk)


class SettingsTests(SimpleTestCase):
    def test_secret_key_is_not_the_one_published_in_the_repository(self):
        """Rapport 2.6 : la clé secrète est écrite en clair dans settings.py."""
        self.assertFalse(settings.SECRET_KEY.startswith("django-insecure-"))

