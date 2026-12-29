"""Shared home, help, global statistics and security settings."""

import json
import re
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from openai import OpenAIError

from apps.accounts.decorators import space_from_path
from apps.authoring.models import ActivityProposal
from apps.classroom.models import SessionCompletion
from apps.core.templatetags.icons import icon
from apps.learning.models import Result
from apps.testing import RevisetechTestCase


class DashboardHomeTests(RevisetechTestCase):
    def test_each_role_lands_on_its_entry_page(self):
        expected = {
            "teacher": "teacher_space_home",
            "designer": "designer_space_home",
            "regulator": "regulator_space_home",
            "student": "student_home",
        }
        for attribute, name in expected.items():
            with self.subTest(account=attribute):
                self.login(getattr(self, attribute))
                response = self.client.get(reverse("dashboard_home"))
                self.assertRedirects(response, reverse(name))

    def test_anonymous_user_is_sent_to_login(self):
        response = self.client.get(reverse("dashboard_home"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_designer_counters_only_count_own_content(self):
        mine = self.make_sequence()
        self.make_sequence(name="Validée", status="VALIDATED")
        theirs = self.make_sequence(creator=self.other_designer)
        self.make_sequence(
            name="Validée d'autrui",
            status="VALIDATED",
            creator=self.other_designer,
        )
        self.make_session(mine)
        self.make_session(theirs)
        quiz = self.make_quiz(self.make_session(mine, order=2), creator=self.designer)
        ActivityProposal.objects.create(
            activity=quiz, teacher=self.teacher, status="ACCEPTED"
        )
        self.make_quiz(self.make_session(theirs, order=2), creator=self.other_designer)

        self.login(self.designer)
        response = self.client.get(reverse("designer_space_home"))

        self.assertEqual(response.context["sequences_count"], 2)
        self.assertEqual(response.context["validated_count"], 1)
        self.assertEqual(response.context["shared_activities_count"], 1)

    def test_designer_home_shows_the_four_entries(self):
        self.login(self.designer)
        response = self.client.get(reverse("designer_space_home"))

        for label in (
            "Atelier de conception",
            "Banque des activités",
            "Séquences validées",
            "Suivi des apprentissages",
        ):
            self.assertContains(response, label)
        self.assertContains(response, f'href="{reverse("designer_dashboard")}"')
        self.assertContains(response, f'href="{reverse("activity_bank")}"')
        self.assertContains(response, f'href="{reverse("designer_validated")}"')
        self.assertContains(response, f'href="{reverse("apprenticeship_stats")}"')

    def test_regulator_home_is_a_three_tile_grid(self):
        self.make_sequence(name="Séquence à examiner", status="SUBMITTED")
        self.make_sequence(name="Séquence validée", status="VALIDATED")
        self.login(self.regulator2)
        response = self.client.get(reverse("regulator_space_home"))

        for label in (
            "Séquences à valider",
            "Séquences validées",
            "Suivi des apprentissages",
        ):
            self.assertContains(response, label)
        self.assertContains(response, 'class="space-grid space-grid--three"')
        self.assertContains(response, f'href="{reverse("regulator_to_validate")}"')
        self.assertContains(response, f'href="{reverse("regulator_validated")}"')
        self.assertContains(response, f'href="{reverse("regulator_results")}"')
        self.assertNotContains(response, "Intentions")

    def test_teacher_counters_only_count_own_classes(self):
        self.login(self.teacher)
        context = self.client.get(reverse("teacher_space_home")).context
        self.assertEqual((context["classes_count"], context["students_count"]), (1, 1))
        self.login(self.other_teacher)
        context = self.client.get(reverse("teacher_space_home")).context
        self.assertEqual((context["classes_count"], context["students_count"]), (0, 0))

    def test_teacher_home_offers_classes_results_and_bank(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher_space_home"))
        self.assertContains(response, f'href="{reverse("teacher_classes")}"')
        self.assertContains(response, f'href="{reverse("teacher:results")}"')
        self.assertContains(response, "Banque des activités")
        self.assertContains(response, f'href="{reverse("teacher:activity_bank")}"')

    def test_help_page_adapts_to_the_role(self):
        for user, role in ((self.student, "Élève"), (self.regulator2, "Régulateur")):
            with self.subTest(role=role):
                self.login(user)
                response = self.client.get(reverse("help_page"))
                self.assertEqual(response.context["role"], role)

    def test_the_burger_offers_the_student_space_to_a_teacher(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher_space_home"))
        self.assertContains(response, reverse("student_space_home"))


class SpaceHomeRoutesTests(RevisetechTestCase):
    """Each space has its home, open to accounts holding its role."""

    def test_every_space_home_opens_for_its_role(self):
        pages = {
            "designer": "designer_space_home",
            "teacher": "teacher_space_home",
            "regulator2": "regulator_space_home",
        }
        for attribute, name in pages.items():
            with self.subTest(account=attribute):
                self.login(getattr(self, attribute))
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_each_space_home_names_its_space(self):
        pages = {
            "designer": ("designer_space_home", "Concepteur"),
            "teacher": ("teacher_space_home", "Enseignant"),
            "regulator2": ("regulator_space_home", "Régulateur"),
        }
        for attribute, (name, role) in pages.items():
            with self.subTest(account=attribute):
                self.login(getattr(self, attribute))
                response = self.client.get(reverse(name))
                self.assertEqual(response.context["role"], role)

    def test_a_teacher_cannot_open_the_designer_home(self):
        self.login(self.teacher)
        self.assertEqual(self.client.get(reverse("designer_space_home")).status_code, 403)

    def test_a_designer_opens_the_teacher_home(self):
        self.login(self.designer)
        response = self.client.get(reverse("teacher_space_home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Mes Classes")
        self.assertContains(response, "Préparation")
        self.assertNotContains(response, "Atelier de conception")

    def test_the_student_space_home_leads_to_the_arena(self):
        self.login(self.student)
        self.assertRedirects(
            self.client.get(reverse("student_space_home")),
            reverse("student_home"),
        )


class SpaceHomeTests(RevisetechTestCase):
    """Each space home opens the pages of its space."""

    def test_the_designer_home_no_longer_offers_the_catalogue_button(self):
        self.login(self.designer)
        response = self.client.get(reverse("designer_dashboard"))
        self.assertNotContains(
            response,
            f'href="{reverse("catalogue_index")}"',
        )

    def test_the_preparation_page_no_longer_offers_the_catalogue(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:preparation"))
        self.assertNotContains(
            response,
            f'href="{reverse("teacher_catalogue_index")}"',
        )
        self.assertNotContains(response, "Banque des activités")
        self.assertContains(response, f'href="{reverse("teacher_preparation_new")}"')
    
    def test_the_regulator_working_pages_have_no_title(self):
        self.login(self.regulator2)
        for name in (
            "regulator_to_validate",
            "regulator_validated",
            "regulator_results",
        ):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, "Espace Régulateur")


class MenuTests(RevisetechTestCase):
    """The dropdown leads to spaces, not to work pages."""

    def menu(self, user, page):
        self.login(user)
        html = self.client.get(reverse(page)).content.decode()
        return html.split('id="dashboardMenu"', 1)[1].split("</nav>", 1)[0]

    def test_a_designer_sees_his_three_spaces(self):
        menu = self.menu(self.designer, "designer_dashboard")
        for name in ("student_space_home", "teacher_space_home", "designer_space_home"):
            self.assertIn(f'href="{reverse(name)}"', menu)
        self.assertNotIn("Espace régulateur", menu)
        self.assertNotIn("Espace administrateur", menu)
        self.assertNotIn(f'href="{reverse("designer_dashboard")}"', menu)
        self.assertNotIn(f'href="{reverse("catalogue_index")}"', menu)
        self.assertNotIn(f'href="{reverse("teacher_catalogue_index")}"', menu)

    def test_a_teacher_sees_his_two_spaces(self):
        menu = self.menu(self.teacher, "teacher_classes")
        for name in ("student_space_home", "teacher_space_home"):
            self.assertIn(f'href="{reverse(name)}"', menu)
        self.assertNotIn("Espace concepteur", menu)
        self.assertNotIn(f'href="{reverse("teacher_classes")}"', menu)

    def test_a_regulator_sees_his_four_spaces(self):
        menu = self.menu(self.regulator2, "regulator_space_home")
        for name in ("student_space_home", "teacher_space_home", "designer_space_home", "regulator_space_home"):
            self.assertIn(f'href="{reverse(name)}"', menu)
        self.assertNotIn("Espace administrateur", menu)

    def test_a_student_gets_no_space_entries(self):
        menu = self.menu(self.student, "join_class")
        self.assertNotIn("Espace élève", menu)
        self.assertNotIn("Espace enseignant", menu)
        self.assertIn("Notifications", menu)

    def test_the_menu_stays_french_whatever_the_browser_language(self):
        self.login(self.teacher)
        self.client.cookies["django_language"] = "en"
        response = self.client.get(
            reverse("teacher_space_home"),
            HTTP_ACCEPT_LANGUAGE="en",
        )

        self.assertContains(response, "Aide")
        self.assertContains(response, "Déconnexion")
        self.assertNotContains(response, "Help")
        self.assertNotContains(response, "Logout")

    def test_the_anonymous_menu_has_no_help_entry(self):
        self.client.logout()
        html = self.client.get(reverse("login")).content.decode()
        menu = html.split('id="dashboardMenu"', 1)[1].split("</nav>", 1)[0]
        self.assertNotIn("Aide", menu)
        self.assertNotIn(reverse("help_page"), menu)
        self.assertIn("Installer l’application", menu)        

    def test_the_menu_has_no_language_selector(self):
        for user, page in (
            (self.teacher, "teacher_space_home"),
            (self.designer, "designer_space_home"),
            (self.student, "join_class"),
            (None, "login"),
        ):
            with self.subTest(account=user.username if user else "anonymous"):
                if user:
                    menu = self.menu(user, page)
                else:
                    self.client.logout()
                    html = self.client.get(reverse(page)).content.decode()
                    menu = html.split('id="dashboardMenu"', 1)[1].split("</nav>", 1)[0]
                self.assertNotIn("Langue", menu)
                self.assertNotIn("setlang", menu)

    def test_an_administrator_sees_five_spaces(self):
        self.admin.is_staff = True
        self.admin.save()
        menu = self.menu(self.admin, "designer_space_home")
        for name in ("student_space_home", "teacher_space_home", "designer_space_home", "regulator_space_home", "admin:index"):
            self.assertIn(f'href="{reverse(name)}"', menu)

    def test_the_menu_keeps_no_home_entry(self):
        for user, page in ((self.designer, "designer_space_home"), (self.teacher, "teacher_space_home")):
            with self.subTest(account=user.username):
                self.assertNotIn("Accueil", self.menu(user, page))

    def test_the_current_space_is_highlighted(self):
        menu = self.menu(self.designer, "designer_dashboard")
        self.assertEqual(menu.count("text-primary fw-bold"), 1)
        self.assertIn(
            f'href="{reverse("designer_space_home")}" class="text-primary fw-bold',
            menu,
        )
        menu = self.menu(self.designer, "teacher_space_home")
        self.assertEqual(menu.count("text-primary fw-bold"), 1)
        self.assertIn(
            f'href="{reverse("teacher_space_home")}" class="text-primary fw-bold',
            menu,
        )

    def test_the_banner_follows_the_current_space(self):
        self.login(self.designer)
        response = self.client.get(reverse("designer_dashboard"))
        self.assertContains(
            response,
            f'href="{reverse("designer_space_home")}" class="fs-4 fw-bold text-decoration-none"',
        )
        response = self.client.get(reverse("teacher_space_home"))
        self.assertContains(
            response,
            f'href="{reverse("teacher_space_home")}" class="fs-4 fw-bold text-decoration-none"',
        )

    def test_the_space_is_read_from_the_path(self):
        self.assertEqual(space_from_path("/teacher/home/"), "Enseignant")
        self.assertEqual(space_from_path("/designer/sequence/12/"), "Concepteur")
        self.assertEqual(space_from_path("/eleve/quiz/3/"), "Élève")
        self.assertEqual(space_from_path("/regulation/review/"), "Régulateur")
        self.assertIsNone(space_from_path("/matiere/2/"))

    def test_the_cartouche_names_the_account_and_its_role(self):
        self.login(self.designer)
        response = self.client.get(reverse("designer_dashboard"))
        self.assertContains(response, '<div class="fw-semibold text-break">design</div>')
        self.assertContains(response, '<div class="small text-muted">Concepteur</div>')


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
        """The snapshot contains the list, activities per sequence and the desk."""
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
        """The five columns of the visibility table are captured."""
        sequence, _, _ = self.make_published_quiz()
        draft = self.make_sequence(name="Brouillon")
        submitted = self.make_sequence(name="Soumise", status="SUBMITTED")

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
        self.assertIn(draft.id, snapshot["designer"]["mine"])
        self.assertIn(submitted.id, snapshot["designer"]["mine"])
        self.assertNotIn(sequence.id, snapshot["designer"]["mine"])
        self.assertIn(
            sequence.id, snapshot["teacher"]["classes"][0]["assigned_sequences"]
        )
        self.assertIn(sequence.id, snapshot["regulator"]["published"])

    def test_compare_succeeds_when_nothing_changed(self):
        """Running the comparison again on its own snapshot reports nothing."""
        self.make_published_quiz()

        with TemporaryDirectory() as directory:
            path, _ = self.make_snapshot(directory)
            stdout = StringIO()
            call_command("visibility_snapshot", "--compare", str(path), stdout=stdout)

        self.assertIn("Visibilité identique", stdout.getvalue())

    def test_compare_fails_when_an_activity_disappears(self):
        """Removing a session from the programme makes the comparison fail."""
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
        """Without --student, the student with the richest path is chosen."""
        _, _, quiz = self.make_published_quiz()
        Result.objects.create(student=self.outsider, activity=quiz, score=1, max_score=1)

        with TemporaryDirectory() as directory:
            path, snapshot = self.make_snapshot(directory)

        self.assertEqual(snapshot["personas"]["student"], self.outsider.pk)


class SettingsTests(SimpleTestCase):
    def test_secret_key_is_not_the_one_published_in_the_repository(self):
        """Report 2.6: the secret key is written in plain text in settings.py."""
        self.assertFalse(settings.SECRET_KEY.startswith("django-insecure-"))


class HealthCheckTests(RevisetechTestCase):
    def test_healthz_reports_ok(self):
        response = self.client.get(reverse("healthz"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    @patch("apps.core.views.views.database_is_ready", return_value=False)
    def test_healthz_reports_unavailable(self, database_is_ready):
        response = self.client.get(reverse("healthz"))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable"})


class BreadcrumbHomeTests(RevisetechTestCase):
    """The « Accueil » breadcrumb link opens the space of the page."""

    def breadcrumb(self, page):
        self.login(self.designer)
        html = self.client.get(reverse(page)).content.decode()
        return html.split('aria-label="Fil d’Ariane"', 1)[1].split("</nav>", 1)[0]

    def test_the_breadcrumb_home_follows_the_space(self):
        designer = self.breadcrumb("designer_dashboard")
        self.assertIn(f'href="{reverse("designer_space_home")}"', designer)
        self.assertNotIn(f'href="{reverse("dashboard_home")}"', designer)
        teacher = self.breadcrumb("teacher:results")
        self.assertIn(f'href="{reverse("teacher_space_home")}"', teacher)
        self.assertNotIn(f'href="{reverse("dashboard_home")}"', teacher)


class IconTagTests(SimpleTestCase):
    def test_a_decorative_icon_is_hidden_from_assistive_technologies(self):
        markup = str(icon("bell"))

        self.assertIn('href="#i-bell"', markup)
        self.assertIn('aria-hidden="true"', markup)

    def test_a_labelled_icon_is_announced(self):
        markup = str(icon("bell", label="Suggestions"))

        self.assertIn('role="img"', markup)
        self.assertIn('aria-label="Suggestions"', markup)

    def test_a_css_class_is_kept(self):
        self.assertIn('class="icon fs-4"', str(icon("home", css="fs-4")))


class IconSpriteTests(SimpleTestCase):
    def sprite(self):
        base = Path(settings.BASE_DIR)
        return (base / "templates" / "partials" / "icon_sprite.html").read_text()

    def test_every_icon_used_by_a_template_exists_in_the_sprite(self):
        sprite = self.sprite()
        available = set(re.findall(r'id="i-([a-z-]+)"', sprite))
        used = set()

        for path in Path(settings.BASE_DIR).rglob("*.html"):
            if {".venv", "staticfiles", "node_modules"} & set(path.parts):
                continue
            used.update(re.findall(r'\{%\s*icon\s+"([a-z-]+)"', path.read_text()))

        self.assertTrue(available)
        self.assertTrue(used)
        self.assertEqual(sorted(used - available), [])

    def test_no_symbol_is_declared_twice(self):
        ids = re.findall(r'id="i-([a-z-]+)"', self.sprite())

        self.assertEqual(sorted(ids), sorted(set(ids)))


class MediaServingTests(SimpleTestCase):
    def test_a_media_file_is_served_as_a_download(self):
        with TemporaryDirectory() as root, override_settings(
            MEDIA_ROOT=root, SERVE_MEDIA=True, DEBUG=False
        ):
            target = Path(root) / "activities" / "cours.pdf"
            target.parent.mkdir(parents=True)
            target.write_bytes(b"%PDF-1.4")

            response = self.client.get("/media/activities/cours.pdf")

            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response["Content-Disposition"],
                "attachment; filename*=UTF-8''cours.pdf",
            )
            self.assertEqual(response["X-Content-Type-Options"], "nosniff")
            response.close()

    def test_media_is_not_served_when_the_switch_is_off(self):
        with TemporaryDirectory() as root, override_settings(
            MEDIA_ROOT=root, SERVE_MEDIA=False, DEBUG=False
        ):
            target = Path(root) / "activities" / "cours.pdf"
            target.parent.mkdir(parents=True)
            target.write_bytes(b"%PDF-1.4")

            response = self.client.get("/media/activities/cours.pdf")

            self.assertEqual(response.status_code, 404)


class LocalAssetTests(RevisetechTestCase):
    def test_the_login_page_loads_no_asset_from_a_cdn(self):
        response = self.client.get(reverse("login"))

        for host in ("cdn.jsdelivr.net", "fonts.googleapis.com", "fonts.gstatic.com"):
            self.assertNotContains(response, host)
        self.assertContains(response, "vendor/bootstrap/bootstrap.min.css")
        self.assertContains(response, "vendor/bootstrap/bootstrap.bundle.min.js")
        self.assertContains(response, "vendor/bootstrap-icons/bootstrap-icons.css")
        self.assertContains(response, "vendor/roboto/roboto.css")

    def test_the_base_templates_do_not_reference_a_cdn(self):
        templates = Path(settings.BASE_DIR) / "templates"
        for name in ("base.html", "base_dashboard.html"):
            text = (templates / name).read_text(encoding="utf-8")
            for host in ("cdn.jsdelivr.net", "fonts.googleapis.com", "fonts.gstatic.com"):
                self.assertNotIn(host, text)


class AICheckCommandTests(SimpleTestCase):
    @override_settings(DEEPSEEK_API_KEY="test-key")
    def test_reports_the_provider_reply(self):
        with patch(
            "apps.core.management.commands.ai_check.DeepSeekService"
        ) as service_class:
            service_class.return_value.complete.return_value = "OK"
            output = StringIO()

            call_command("ai_check", stdout=output)

        self.assertIn("AI provider answered: OK", output.getvalue())
        service_class.return_value.complete.assert_called_once_with(
            "Reply with OK.", "ping", max_tokens=5
        )

    @override_settings(DEEPSEEK_API_KEY="")
    def test_fails_cleanly_without_a_key(self):
        with self.assertRaisesMessage(CommandError, "AI provider check failed"):
            call_command("ai_check", stdout=StringIO())

    @override_settings(DEEPSEEK_API_KEY="test-key")
    def test_fails_cleanly_when_the_provider_is_unreachable(self):
        with patch(
            "apps.core.management.commands.ai_check.DeepSeekService"
        ) as service_class:
            service_class.return_value.complete.side_effect = OpenAIError(
                "offline"
            )

            with self.assertRaisesMessage(
                CommandError, "AI provider check failed"
            ):
                call_command("ai_check", stdout=StringIO())