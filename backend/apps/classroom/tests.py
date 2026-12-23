"""Espace enseignant : classes, préparation des séances, suivi des élèves."""

from io import BytesIO
from unittest.mock import patch

from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook

from ai_services.services import GenerationError
from apps.accounts.templatetags.auth_extras import get_unread_suggestions_count
from apps.authoring.models import ActivityProposal
from apps.classroom.forms import LocalActivityForm
from apps.classroom.models import (
    ActivitySelection,
    Classe,
    SessionCompletion,
    Suggestion,
    SuggestionRead,
)
from apps.classroom.utils import compute_sequence_stats, get_student_global_progress
from apps.core.models import Notification
from apps.learning.models import (
    Badge,
    Result,
    StudentSequencePlan,
    StudentSessionPlan,
    WhiteboardSubmission,
)
from apps.pedagogy.models import Activity, Choice, Question, SessionActivity
from apps.testing import RevisetechTestCase, make_user


class ClassTests(RevisetechTestCase):
    def test_teacher_creates_a_class_with_an_invitation_code(self):
        self.login(self.teacher)
        self.client.post(
            reverse("teacher_classes"),
            {"name": "1re B", "level": "Première", "specialty": "STI2D"},
        )
        classe = Classe.objects.get(name="1re B")
        self.assertEqual(classe.main_teacher, self.teacher)
        self.assertEqual(len(classe.code_invitation), 8)

    def test_invitation_codes_are_different(self):
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT", main_teacher=self.teacher
        )
        self.assertNotEqual(other.code_invitation, self.classe.code_invitation)

    def test_teacher_cannot_open_another_teachers_class(self):
        self.login(self.other_teacher)
        for url_name in ("class_detail", "class_results"):
            with self.subTest(page=url_name):
                response = self.client.get(reverse(url_name, args=[self.classe.id]))
                self.assertEqual(response.status_code, 404)

    def test_student_joins_a_class_with_its_code(self):
        self.login(self.outsider)
        self.client.post(
            reverse("join_class"), {"code_invitation": self.classe.code_invitation.lower()}
        )
        self.assertIn(self.outsider, self.classe.students.all())

    def test_student_can_join_another_class_with_its_code(self):
        """A student already in a class can join another one with the code."""
        other_class = Classe.objects.create(
            name="6ème B",
            level="6ème",
            specialty="Générale",
            main_teacher=self.other_teacher,
        )
        self.login(self.student)

        self.client.post(
            reverse("join_class"),
            {"code_invitation": other_class.code_invitation.lower()},
        )

        self.assertIn(self.student, other_class.students.all())

    def test_wrong_code_does_not_join_any_class(self):
        self.login(self.outsider)
        response = self.client.post(reverse("join_class"), {"code_invitation": "FAUXCODE"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.outsider.student_classes.count(), 0)

    def test_teacher_cannot_access_the_class_invitation_form(self):
        """Verify that teachers cannot access or submit the invitation form."""
        self.login(self.teacher)
        url = reverse("join_class")

        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url).status_code, 403)

    def test_the_class_sequences_page_links_to_the_library(self):
        self.login(self.teacher)
        response = self.client.get(reverse("class_sequences", args=[self.classe.id]))
        self.assertContains(response, "Ajouter une séquence")
        self.assertContains(
            response,
            f'{reverse("teacher_catalogue_index")}?classe={self.classe.id}',
        )
        self.assertNotContains(response, 'name="add_sequences"')

    def test_sequence_assigned_to_the_class_appears_in_student_api(self):
        sequence = self.make_sequence(status="VALIDEE")
        self.classe.sequences.add(sequence)
        self.login(self.student)
        response = self.client.get(reverse("api_student_sequences"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([entry["id"] for entry in response.json()], [sequence.id])

    def test_teacher_cannot_add_a_staff_account_as_student(self):
        """Rapport 2.5 : n'importe quel compte peut être ajouté à une classe par son identifiant."""
        self.login(self.teacher)
        self.client.post(
            reverse("class_students", args=[self.classe.id]),
            {
                "add_student": "1",
                "username": self.other_teacher.username,
                "first_name": "Prof",
                "last_name": "Vo voisin",
            },
        )
        self.assertNotIn(self.other_teacher, self.classe.students.all())

    def test_teacher_cannot_add_a_student_who_belongs_to_another_class(self):
        """A teacher cannot take a student who already belongs to a class."""
        other_class = Classe.objects.create(
            name="6ème B",
            level="6ème",
            specialty="Générale",
            main_teacher=self.other_teacher,
        )
        other_class.students.add(self.outsider)
        self.login(self.teacher)

        response = self.client.post(
            reverse("class_students", args=[self.classe.id]),
            {
                "add_student": "1",
                "username": self.outsider.username,
                "first_name": "Élève",
                "last_name": "Voisin",
            },
        )

        self.assertNotIn(self.outsider, self.classe.students.all())
        messages = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertTrue(
            any("appartient déjà à une classe" in message for message in messages)
        )

    def test_teacher_can_add_a_student_who_belongs_to_no_class(self):
        """A classless account can still be added directly."""
        self.login(self.teacher)

        self.client.post(
            reverse("class_students", args=[self.classe.id]),
            {
                "add_student": "1",
                "username": self.outsider.username,
                "first_name": "Élève",
                "last_name": "Libre",
            },
        )

        self.assertIn(self.outsider, self.classe.students.all())

    def test_teacher_creates_a_student_with_first_and_last_name(self):
        self.login(self.teacher)

        self.client.post(
            reverse("class_students", args=[self.classe.id]),
            {
                "add_student": "1",
                "username": "camille.martin",
                "first_name": "Camille",
                "last_name": "Martin",
            },
        )

        student = self.classe.students.get(username="camille.martin")
        self.assertEqual((student.first_name, student.last_name), ("Camille", "Martin"))

    def test_adding_a_student_requires_first_and_last_name(self):
        self.login(self.teacher)

        self.client.post(
            reverse("class_students", args=[self.classe.id]),
            {"add_student": "1", "username": "camille.martin"},
        )

        self.assertFalse(
            self.classe.students.filter(username="camille.martin").exists()
        )

    def test_the_enrollment_page_lists_the_class_students(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("student_enrollment"),
            {"class_id": self.classe.id},
        )
        content = response.content.decode()
        self.assertContains(response, self.student.username)
        self.assertContains(response, 'name="first_name"')
        self.assertContains(response, 'name="last_name"')
        self.assertContains(response, "Élèves déjà dans la classe (1)")
        self.assertLess(
            content.index(self.student.username),
            content.index("Ajouter l’élève"),
        )

    def test_csv_import_skips_an_account_rejected_by_the_enrollment_rule(self):
        """Verify that CSV imports respect the shared enrollment rule."""
        self.login(self.teacher)
        csv_file = SimpleUploadedFile(
            "eleves.csv",
            f"username\n{self.outsider.username}\n".encode("utf-8"),
            content_type="text/csv",
        )
        url = reverse("import_students_csv", args=[self.classe.id])

        with patch(
            "apps.classroom.views.classes.can_enroll_as_student",
            return_value=False,
        ) as can_enroll:
            self.client.post(url, {"csv_file": csv_file})

        can_enroll.assert_called_once_with(self.outsider)
        self.assertFalse(self.classe.students.filter(pk=self.outsider.pk).exists())

    def test_csv_import_refuses_a_student_who_belongs_to_another_class(self):
        other_class = Classe.objects.create(
            name="6ème B",
            level="6ème",
            specialty="Générale",
            main_teacher=self.other_teacher,
        )
        other_class.students.add(self.outsider)
        self.login(self.teacher)
        csv_file = SimpleUploadedFile(
            "eleves.csv",
            f"username\n{self.outsider.username}\n".encode("utf-8"),
            content_type="text/csv",
        )

        response = self.client.post(
            reverse("import_students_csv", args=[self.classe.id]),
            {"csv_file": csv_file},
        )

        self.assertNotIn(self.outsider, self.classe.students.all())
        messages = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertTrue(any("autre classe" in message for message in messages))

    def test_csv_import_accepts_utf8_file_with_bom(self):
        """Verify that a UTF-8 BOM does not hide the username column."""
        self.login(self.teacher)
        csv_file = SimpleUploadedFile(
            "eleves.csv",
            f"username\n{self.outsider.username}\n".encode("utf-8-sig"),
            content_type="text/csv",
        )
        url = reverse("import_students_csv", args=[self.classe.id])

        self.client.post(url, {"csv_file": csv_file})

        self.assertTrue(self.classe.students.filter(pk=self.outsider.pk).exists())

    def test_csv_import_accepts_semicolon_separator(self):
        """Verify that CSV imports accept semicolon-separated columns."""
        self.login(self.teacher)
        csv_file = SimpleUploadedFile(
            "eleves.csv",
            f"username;first_name\n{self.outsider.username};Camille\n".encode("utf-8"),
            content_type="text/csv",
        )
        url = reverse("import_students_csv", args=[self.classe.id])

        self.client.post(url, {"csv_file": csv_file})

        self.assertTrue(self.classe.students.filter(pk=self.outsider.pk).exists())

    def test_csv_import_reports_a_missing_username_column(self):
        """Verify that CSV imports explain when the username column is missing."""
        self.login(self.teacher)
        csv_file = SimpleUploadedFile(
            "eleves.csv",
            f"pseudo\n{self.outsider.username}\n".encode("utf-8"),
            content_type="text/csv",
        )
        url = reverse("import_students_csv", args=[self.classe.id])

        response = self.client.post(url, {"csv_file": csv_file})

        messages = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertIn(
            "Le fichier CSV doit contenir une colonne « username » ou « identifiant ».",
            messages,
        )
        self.assertFalse(self.classe.students.filter(pk=self.outsider.pk).exists())

    def test_xlsx_import_preserves_leading_zeros_in_username(self):
        """Verify that an Excel upload preserves student identifiers and names."""
        self.login(self.teacher)
        workbook = Workbook()
        workbook.active.append(["Identifiant", "Prénom", "Nom"])
        workbook.active.append(["00123", "Camille", "Martin"])

        with BytesIO() as buffer:
            workbook.save(buffer)
            uploaded_file = SimpleUploadedFile(
                "eleves.xlsx",
                buffer.getvalue(),
                content_type=(
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                ),
            )

        url = reverse("import_students_csv", args=[self.classe.id])
        self.client.post(url, {"csv_file": uploaded_file})

        student = self.classe.students.get(username="00123")
        self.assertEqual(student.first_name, "Camille")
        self.assertEqual(student.last_name, "Martin")

    def test_xlsx_import_generates_username_from_names(self):
        """Verify that an Excel row without a username creates a student."""
        self.login(self.teacher)
        workbook = Workbook()
        workbook.active.append(["Identifiant", "Prénom", "Nom"])
        workbook.active.append([None, "Élodie", "Noël"])

        with BytesIO() as buffer:
            workbook.save(buffer)
            uploaded_file = SimpleUploadedFile("eleves.xlsx", buffer.getvalue())

        url = reverse("import_students_csv", args=[self.classe.id])
        self.client.post(url, {"csv_file": uploaded_file})

        student = self.classe.students.get(username="elodienoel")
        self.assertEqual(student.first_name, "Élodie")
        self.assertEqual(student.last_name, "Noël")

    def test_the_classes_page_shows_the_global_overview(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher_classes"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Toutes")
        self.assertContains(response, self.classe.name)
        self.assertContains(response, "+ Nouvelle classe")
        self.assertContains(response, reverse("teacher:sequences"))
        self.assertContains(response, reverse("student_directory"))
        self.assertContains(response, reverse("teacher:results"))

    def test_the_class_hub_marks_its_class_tab(self):
        self.login(self.teacher)
        response = self.client.get(reverse("class_detail", args=[self.classe.id]))
        tabs = response.context["class_tabs"]
        self.assertEqual(tabs[0]["label"], "Toutes")
        self.assertFalse(tabs[0]["active"])
        self.assertEqual(tabs[1]["label"], self.classe.name)
        self.assertTrue(tabs[1]["active"])

    def test_the_toutes_tab_keeps_the_section(self):
        self.login(self.teacher)
        sections = {
            "class_sequences": "teacher:sequences",
            "class_students": "student_directory",
            "class_results": "teacher:results",
        }
        for page, target in sections.items():
            with self.subTest(page=page):
                response = self.client.get(reverse(page, args=[self.classe.id]))
                self.assertEqual(
                    response.context["class_tabs"][0]["url"],
                    reverse(target),
                )

    def test_a_class_sequence_card_carries_the_same_figures(self):
        sequence = self.make_sequence(status="VALIDEE", name="Séquence de classe")
        self.make_session(sequence)
        self.classe.sequences.add(sequence)
        self.login(self.teacher)
        response = self.client.get(reverse("class_sequences", args=[self.classe.id]))
        card = response.context["sequence_cards"][0]
        self.assertEqual(card["sequence"], sequence)
        self.assertEqual(card["session_count"], 1)
        self.assertEqual(card["classes"], [])
        self.assertContains(response, "Séquence de classe")

    def test_the_class_sequences_page_puts_its_actions_in_the_tab_row(self):
        self.login(self.teacher)
        response = self.client.get(reverse("class_sequences", args=[self.classe.id]))
        self.assertEqual(
            [action["label"] for action in response.context["tab_actions"]],
            ["Ajouter une séquence"],
        )
        self.assertTrue(response.context["hide_class_form"])
        self.assertNotContains(response, "+ Nouvelle classe")
        self.assertNotContains(response, "classSuggestionModal")
        self.assertNotContains(response, f"Séquences de {self.classe.name}")
        self.assertContains(response, f"?classe={self.classe.id}")

    def test_the_results_page_puts_the_suggestion_in_place_of_creation(self):
        self.login(self.teacher)
        response = self.client.get(reverse("class_results", args=[self.classe.id]))
        self.assertEqual(
            [action["label"] for action in response.context["tab_actions"]],
            ["Résultats par élève", "Résultats globaux", "Suggérer"],
        )
        self.assertTrue(response.context["hide_class_form"])
        self.assertContains(response, 'data-bs-target="#classSuggestionModal"')
        self.assertNotContains(response, "+ Nouvelle classe")

    def test_the_students_page_hides_the_new_class_button(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("class_students", args=[self.classe.id])
        )
        self.assertTrue(response.context["hide_class_form"])
        self.assertNotContains(response, "+ Nouvelle classe")

    def test_the_class_sequence_card_shows_who_worked(self):
        sequence = self.make_sequence(status="VALIDEE", name="Séquence suivie")
        session = self.make_session(sequence)
        quiz = self.make_quiz(session, title="Quiz suivi")
        self.classe.sequences.add(sequence)
        Result.objects.create(
            student=self.student, activity=quiz, score=1, max_score=1
        )
        self.login(self.teacher)
        response = self.client.get(
            reverse("class_sequences", args=[self.classe.id])
        )
        card = response.context["sequence_cards"][0]
        line = card["work_lines"][0]
        self.assertEqual((line["worked"], line["total"]), (1, 1))
        self.assertEqual(line["students"], [self.student.username])
        self.assertContains(response, "1/1")
        self.assertContains(response, self.student.username)

    def test_a_new_class_opens_its_hub(self):
        self.login(self.teacher)
        response = self.client.post(
            reverse("teacher:classes"),
            {"name": "1re B", "level": "Première", "specialty": "STI2D"},
        )
        classe = Classe.objects.get(name="1re B")
        self.assertRedirects(
            response,
            reverse("class_detail", args=[classe.id]),
        )

    def test_the_teacher_entry_serves_the_tiles_not_the_classes(self):
        self.login(self.teacher)
        response = self.client.get("/teacher/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'href="{reverse("teacher_classes")}"')
        self.assertEqual(
            self.client.get(reverse("teacher_classes")).status_code, 200
        )

    def test_old_preparations_url_redirects_to_the_preparation_page(self):
        self.login(self.teacher)
        response = self.client.get("/teacher/preparations/")
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response["Location"], reverse("teacher:preparation"))
        
    def test_a_student_cannot_open_the_teacher_grid(self):
        self.login(self.student)
        self.assertEqual(self.client.get(reverse("teacher:classes")).status_code, 403)

    def test_class_work_lives_under_the_teacher_tree(self):
        self.assertEqual(
            reverse("prepare_session", args=[self.classe.id, 1]),
            f"/teacher/classes/{self.classe.id}/sessions/1/prepare/",
        )

    def test_the_old_class_root_no_longer_exists(self):
        response = self.client.get(f"/class/{self.classe.id}/sequence/1/")
        self.assertEqual(response.status_code, 404)

    def test_old_student_urls_redirect_to_the_plural_tree(self):
        self.login(self.teacher)
        legacy = {
            "student_profile_legacy": "student_profile",
            "student_results_legacy": "student_results",
            "generate_student_activation_legacy": "generate_student_activation",
        }
        for old_name, new_name in legacy.items():
            with self.subTest(page=old_name):
                response = self.client.get(reverse(old_name, args=[self.student.id]))
                self.assertEqual(response.status_code, 301)
                self.assertEqual(
                    response["Location"],
                    reverse(new_name, args=[self.student.id]),
                )

    def test_old_results_url_gains_a_trailing_slash(self):
        self.login(self.teacher)
        response = self.client.get("/teacher/results")
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response["Location"], reverse("teacher:results"))


class SessionPreparationTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence, self.session, self.quiz = self.make_published_quiz()
        self.login(self.teacher)

    def test_prepare_page_opens_and_lists_the_activities(self):
        response = self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id])
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["all_activities"], [self.quiz])

    def test_opening_the_preparation_page_stamps_the_session(self):
        self.client.get(reverse("prepare_session", args=[self.classe.id, self.session.id]))
        completion = SessionCompletion.objects.get(classe=self.classe, session=self.session)
        self.assertIsNotNone(completion.prepared_at)

    def test_toggling_a_session_marks_it_done_then_not_done(self):
        url = reverse("toggle_session_completion", args=[self.classe.id, self.session.id])
        self.assertTrue(self.client.post(url).json()["is_completed"])
        self.assertFalse(self.client.post(url).json()["is_completed"])
        self.assertEqual(SessionCompletion.objects.count(), 1)

    def test_toggling_an_activity_hides_it_from_students(self):
        url = reverse("toggle_activity_usage", args=[self.classe.id, self.quiz.id])
        self.assertFalse(self.client.post(url).json()["is_used"])
        self.login(self.student)
        response = self.client.get(reverse("activity_detail", args=[self.quiz.id]))
        self.assertEqual(response.status_code, 404)

    def test_other_teacher_cannot_change_the_preparation(self):
        self.login(self.other_teacher)
        url = reverse("toggle_activity_usage", args=[self.classe.id, self.quiz.id])
        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertTrue(ActivitySelection.objects.get(activity=self.quiz).is_used)

    def test_teacher_creates_a_local_activity_for_the_class(self):
        self.client.post(
            reverse("create_local_activity", args=[self.classe.id, self.session.id]),
            {"title": "Rappel de cours", "activity_type": "COURSE", "content": "…"},
        )
        local = Activity.objects.get(title="Rappel de cours")
        self.assertTrue(local.is_local)
        self.assertEqual((local.classe, local.creator), (self.classe, self.teacher))

    def test_local_activity_is_validated_for_the_session(self):
        self.client.post(
            reverse("create_local_activity", args=[self.classe.id, self.session.id]),
            {"title": "Rappel de cours", "activity_type": "COURSE", "content": "…"},
        )
        local = Activity.objects.get(title="Rappel de cours")
        link = SessionActivity.objects.get(session=self.session, activity=local)
        self.assertTrue(link.is_validated)

    def test_local_activity_form_accepts_audio_video_and_packages(self):
        for filename in (
            "podcast.mp3",
            "capsule.mp4",
            "animation.scorm",
            "exercice.h5p",
        ):
            with self.subTest(filename=filename):
                form = LocalActivityForm(
                    data={
                        "title": "Média",
                        "activity_type": "COURSE",
                        "content": "",
                    },
                    files={
                        "file_upload": SimpleUploadedFile(filename, b"data")
                    },
                )
                self.assertTrue(form.is_valid(), form.errors)

    def test_local_activity_pages_accept_files_and_links(self):
        create = self.client.get(
            reverse("create_local_activity", args=[self.classe.id, self.session.id])
        )
        self.assertContains(create, 'enctype="multipart/form-data"')
        self.assertContains(create, 'name="external_url"')
        self.assertContains(create, 'name="file_upload"')

        self.client.post(
            reverse("create_local_activity", args=[self.classe.id, self.session.id]),
            {"title": "Rappel de cours", "activity_type": "COURSE", "content": "…"},
        )
        local = Activity.objects.get(title="Rappel de cours")
        edit = self.client.get(
            reverse(
                "edit_local_activity",
                args=[self.classe.id, self.session.id, local.id],
            )
        )
        self.assertContains(edit, 'enctype="multipart/form-data"')
        self.assertContains(edit, 'name="external_url"')
        self.assertContains(edit, 'name="file_upload"')

    def test_a_local_quiz_appears_in_the_session_preparation(self):
        self.client.post(
            reverse("create_local_activity", args=[self.classe.id, self.session.id]),
            {
                "title": "Quiz de fin",
                "activity_type": "QUIZ",
                "content": "Consignes",
            },
        )
        quiz = Activity.objects.get(title="Quiz de fin")

        response = self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id])
        )

        self.assertIn(quiz, response.context["all_activities"])
        self.assertContains(response, "Quiz de fin")
        self.assertContains(response, quiz.get_activity_type_display())

    def test_local_activity_can_be_edited_from_preparation(self):
        self.client.post(
            reverse("create_local_activity", args=[self.classe.id, self.session.id]),
            {"title": "Rappel de cours", "activity_type": "COURSE", "content": "Ancien contenu"},
        )
        local = Activity.objects.get(title="Rappel de cours")
        edit_url = reverse(
            "edit_local_activity",
            args=[self.classe.id, self.session.id, local.id],
        )

        prepare = self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id])
        )
        response = self.client.post(
            edit_url,
            {
                "title": "Rappel modifié",
                "activity_type": "EXERCISE",
                "content": "Nouveau contenu",
            },
        )

        local.refresh_from_db()
        self.assertContains(prepare, edit_url)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response["Location"],
            reverse("prepare_session", args=[self.classe.id, self.session.id]),
        )
        self.assertEqual(local.title, "Rappel modifié")
        self.assertEqual(local.activity_type, "EXERCISE")
        self.assertEqual(local.content, "Nouveau contenu")

    def test_global_activity_cannot_be_edited_from_preparation(self):
        edit_url = reverse(
            "edit_local_activity",
            args=[self.classe.id, self.session.id, self.quiz.id],
        )

        prepare = self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id])
        )
        response = self.client.get(edit_url)

        self.assertNotContains(prepare, edit_url)
        self.assertEqual(response.status_code, 404)

    def test_other_teacher_cannot_edit_a_local_activity(self):
        self.client.post(
            reverse("create_local_activity", args=[self.classe.id, self.session.id]),
            {"title": "Rappel de cours", "activity_type": "COURSE", "content": "…"},
        )
        local = Activity.objects.get(title="Rappel de cours")
        self.login(self.other_teacher)

        response = self.client.get(
            reverse(
                "edit_local_activity",
                args=[self.classe.id, self.session.id, local.id],
            )
        )
        self.client.post(
            reverse(
                "edit_local_activity",
                args=[self.classe.id, self.session.id, local.id],
            ),
            {
                "title": "Activité voisine",
                "activity_type": "COURSE",
                "content": "…",
            },
        )

        local.refresh_from_db()
        self.assertEqual(response.status_code, 404)
        self.assertEqual(local.title, "Rappel de cours")

    def test_moving_an_activity_changes_the_order_for_the_class_only(self):
        second = self.make_quiz(self.session, title="Second quiz")
        self.client.post(
            reverse("move_activity", args=[self.classe.id, self.session.id, second.id, "up"])
        )
        response = self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id])
        )
        self.assertEqual(response.context["all_activities"], [second, self.quiz])

    def test_draft_activity_cannot_be_cloned(self):
        """Une activité non validée ne doit pas être copiable."""
        draft = self.make_quiz(self.make_session(self.make_sequence()), title="Non validé")
        self.client.post(
            reverse("add_existing_activity", args=[self.classe.id, self.session.id]),
            {"global_activity_id": draft.id},
        )
        self.assertFalse(Activity.objects.filter(is_local=True, title__startswith="Non validé").exists())

    def test_cloned_quiz_keeps_its_questions(self):
        """Rapport 3.5 : la copie d'un quiz ne reprend pas ses questions."""
        self.client.post(
            reverse("add_existing_activity", args=[self.classe.id, self.session.id]),
            {"global_activity_id": self.quiz.id},
        )
        copy = Activity.objects.get(is_local=True)
        self.assertEqual(copy.cloned_from, self.quiz)
        self.assertEqual(copy.creator, self.teacher)
        self.assertEqual(copy.questions.count(), self.quiz.questions.count())
        self.assertEqual(
            copy.questions.get().choices.count(),
            self.quiz.questions.get().choices.count(),
        )

    def test_add_activity_modal_only_lists_validated_activities(self):
        draft = self.make_quiz(
            self.make_session(self.make_sequence()),
            title="Brouillon",
        )
        response = self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id])
        )
        self.assertIn(self.quiz, response.context["all_global_activities"])
        self.assertNotIn(draft, response.context["all_global_activities"])

    def test_teacher_can_lock_the_sequence_progression_for_a_class(self):
        url = reverse(
            "set_sequence_progression_lock",
            args=[self.classe.id, self.sequence.id],
        )

        self.client.post(url, {"is_locked": "1"})
        self.assertTrue(
            self.classe.locked_sequences.filter(pk=self.sequence.pk).exists()
        )

        self.client.post(url, {})
        self.assertFalse(
            self.classe.locked_sequences.filter(pk=self.sequence.pk).exists()
        )

    def test_teacher_can_lock_a_session_progression_for_a_class(self):
        url = reverse(
            "set_session_progression_lock",
            args=[self.classe.id, self.session.id],
        )

        self.client.post(url, {"is_locked": "1"})
        completion = SessionCompletion.objects.get(
            classe=self.classe,
            session=self.session,
        )
        self.assertTrue(completion.is_locked)

        self.client.post(url, {})
        completion.refresh_from_db()
        self.assertFalse(completion.is_locked)
        

class StudentFollowUpTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence, self.session, self.quiz = self.make_published_quiz(questions=2)

    def test_teacher_opens_the_profile_of_own_student(self):
        self.login(self.teacher)
        response = self.client.get(reverse("student_profile", args=[self.student.id]))
        self.assertEqual(response.status_code, 200)

    def test_teacher_cannot_open_the_profile_of_another_class_student(self):
        self.login(self.teacher)
        response = self.client.get(reverse("student_profile", args=[self.outsider.id]))
        self.assertEqual(response.status_code, 403)

    def test_student_cannot_read_another_students_results(self):
        self.login(self.outsider)
        response = self.client.get(reverse("student_results", args=[self.student.id]))
        self.assertNotEqual(response.status_code, 200)

    def test_teacher_sends_a_suggestion_to_own_student(self):
        self.login(self.teacher)
        self.client.post(
            reverse("student_results", args=[self.student.id]),
            {"activity": self.quiz.id, "message": "À revoir avant le contrôle."},
        )
        suggestion = Suggestion.objects.get()
        self.assertEqual((suggestion.teacher, suggestion.student), (self.teacher, self.student))
        self.assertFalse(SuggestionRead.objects.filter(suggestion=suggestion).exists())

    def test_the_results_page_offers_both_suggestions(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("student_results", args=[self.student.id])
        )
        self.assertContains(response, 'data-bs-target="#suggestionModal"')
        self.assertContains(
            response, 'data-bs-target="#sessionSuggestionModal"'
        )
        self.assertContains(response, "+ Suggérer une séance")

    def test_teacher_sends_a_session_suggestion_to_a_student(self):
        self.login(self.teacher)
        self.client.post(
            reverse("student_results", args=[self.student.id]),
            {"session": self.session.id, "message": "Revois cette séance."},
        )
        suggestion = Suggestion.objects.get()
        self.assertEqual(
            (suggestion.student, suggestion.session, suggestion.activity),
            (self.student, self.session, None),
        )

    def test_suggestion_list_marks_everything_read(self):
        suggestion = Suggestion.objects.create(
            teacher=self.teacher, student=self.student, activity=self.quiz
        )
        self.login(self.student)
        self.client.get(reverse("suggestion_list"))
        self.assertTrue(
            SuggestionRead.objects.filter(
                suggestion=suggestion, student=self.student
            ).exists()
        )

    def test_notification_page_displays_and_marks_notifications_read(self):
        notification = Notification.objects.create(
            recipient=self.student,
            title="Archivage automatique dans 7 jours",
            message="La séquence sera archivée.",
            key="test-notification",
        )
        self.login(self.student)

        response = self.client.get(reverse("suggestion_list"))

        self.assertContains(response, "Archivage automatique dans 7 jours")
        notification.refresh_from_db()
        self.assertIsNotNone(notification.read_at)

    def test_opening_notifications_does_not_read_another_users_notice(self):
        other = Notification.objects.create(
            recipient=self.outsider,
            title="Pour un autre élève",
            key="test-other",
        )
        self.login(self.student)

        self.client.get(reverse("suggestion_list"))

        other.refresh_from_db()
        self.assertIsNone(other.read_at)

    def test_menu_badge_adds_suggestions_and_notifications(self):
        Suggestion.objects.create(
            teacher=self.teacher, student=self.student, activity=self.quiz
        )
        Notification.objects.create(
            recipient=self.student,
            title="Information",
            key="test-badge",
        )

        self.assertEqual(get_unread_suggestions_count(self.student), 2)

        self.login(self.student)
        self.client.get(reverse("suggestion_list"))

        self.assertEqual(get_unread_suggestions_count(self.student), 0)

    def test_teacher_sends_a_session_suggestion_to_the_whole_class(self):
        sequence, _, _ = self.make_published_quiz()
        session = self.make_session(sequence, order=2, is_validated=True)
        SessionCompletion.objects.create(
            classe=self.classe, session=session, is_included=True
        )
        self.login(self.teacher)

        self.client.post(
            reverse("class_results", args=[self.classe.id]),
            {
                "session": session.id,
                "students": [self.student.id],
                "message": "Toute la classe.",
            },
        )

        suggestion = Suggestion.objects.get()
        self.assertEqual(suggestion.classe, self.classe)
        self.assertIsNone(suggestion.student)
        self.assertEqual(suggestion.session, session)

    def test_a_session_suggestion_reaches_only_the_checked_students(self):
        sequence, _, _ = self.make_published_quiz()
        session = self.make_session(sequence, order=2, is_validated=True)
        SessionCompletion.objects.create(
            classe=self.classe, session=session, is_included=True
        )
        self.classe.students.add(self.outsider)
        self.login(self.teacher)

        self.client.post(
            reverse("class_results", args=[self.classe.id]),
            {"session": session.id, "students": [self.outsider.id]},
        )

        suggestion = Suggestion.objects.get()
        self.assertEqual(suggestion.student, self.outsider)
        self.assertIsNone(suggestion.classe)

    def test_teacher_suggests_an_activity_to_the_whole_class(self):
        _, _, quiz = self.make_published_quiz()
        second = make_user("eleve2")
        self.classe.students.add(second)
        self.login(self.teacher)

        response = self.client.post(
            reverse("class_results", args=[self.classe.id]),
            {"activity": quiz.id, "audience": "all"},
        )

        suggestion = Suggestion.objects.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(suggestion.classe, self.classe)
        self.assertIsNone(suggestion.student)
        self.assertEqual(suggestion.activity, quiz)
        self.assertIsNone(suggestion.session)

    def test_teacher_suggests_an_activity_to_selected_students(self):
        _, _, quiz = self.make_published_quiz()
        self.classe.students.add(self.outsider)
        self.login(self.teacher)

        self.client.post(
            reverse("class_results", args=[self.classe.id]),
            {
                "activity": quiz.id,
                "audience": "selected",
                "students": [self.outsider.id],
            },
        )

        suggestion = Suggestion.objects.get()
        self.assertEqual(suggestion.student, self.outsider)
        self.assertIsNone(suggestion.classe)
        self.assertEqual(suggestion.activity, quiz)

    def test_the_class_suggestion_modal_is_collapsible_with_collective_choice(self):
        self.make_published_quiz()
        self.login(self.teacher)

        response = self.client.get(
            reverse("class_results", args=[self.classe.id])
        )

        self.assertContains(response, 'name="audience"')
        self.assertContains(response, 'value="all"')
        self.assertContains(response, "Tous les élèves de la classe")
        self.assertContains(response, 'data-bs-target="#suggestStudentList"')
        self.assertContains(response, 'id="suggestStudentList"')
        self.assertNotContains(response, "accordion")

    def test_a_class_suggestion_accepts_only_one_target(self):
        sequence, _, quiz = self.make_published_quiz()
        session = self.make_session(
            sequence,
            order=2,
            name="Séance cible",
            is_validated=True,
        )
        SessionCompletion.objects.create(
            classe=self.classe,
            session=session,
            is_included=True,
        )
        self.login(self.teacher)

        self.client.post(
            reverse("class_results", args=[self.classe.id]),
            {
                "activity": quiz.id,
                "session": session.id,
                "audience": "all",
            },
        )

        self.assertFalse(Suggestion.objects.exists())

    def test_the_sequences_page_ignores_a_suggestion_post(self):
        sequence, _, _ = self.make_published_quiz()
        session = self.make_session(sequence, order=2, is_validated=True)
        SessionCompletion.objects.create(
            classe=self.classe, session=session, is_included=True
        )
        self.login(self.teacher)

        response = self.client.post(
            reverse("class_sequences", args=[self.classe.id]),
            {"session": session.id},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Suggestion.objects.exists())

    def test_a_student_outside_the_class_is_never_suggested(self):
        sequence, _, _ = self.make_published_quiz()
        session = self.make_session(sequence, order=2, is_validated=True)
        SessionCompletion.objects.create(
            classe=self.classe, session=session, is_included=True
        )
        self.login(self.teacher)

        self.client.post(
            reverse("class_results", args=[self.classe.id]),
            {"session": session.id, "students": [self.outsider.id]},
        )

        self.assertFalse(Suggestion.objects.exists())

    def test_a_class_suggestion_refuses_a_session_outside_the_class(self):
        other = self.make_sequence(status="VALIDEE", name="Hors classe")
        session = self.make_session(other, is_validated=True)
        self.login(self.teacher)

        self.client.post(
            reverse("class_results", args=[self.classe.id]),
            {"session": session.id, "students": [self.student.id]},
        )

        self.assertFalse(Suggestion.objects.exists())

    def test_the_results_page_shows_a_score_for_each_sequence(self):
        sequence, _, quiz = self.make_published_quiz()
        Result.objects.create(
            student=self.student, activity=quiz, score=5, max_score=10
        )
        self.login(self.teacher)

        response = self.client.get(
            reverse("class_results", args=[self.classe.id])
        )

        self.assertNotContains(response, "accordion")
        scores = {
            item["sequence"]: item["score"]
            for item in response.context["student_data"][0]["sequence_scores"]
        }
        self.assertEqual(scores[sequence], 50.0)

    def test_the_profile_lists_the_sequence_the_student_postponed(self):
        StudentSequencePlan.objects.create(
            student=self.student,
            sequence=self.sequence,
            position=1,
            is_postponed=True,
        )
        self.login(self.teacher)

        response = self.client.get(reverse("student_profile", args=[self.student.id]))

        self.assertEqual(
            [plan.sequence for plan in response.context["postponed_sequences"]],
            [self.sequence],
        )

    def test_the_profile_lists_the_session_the_student_postponed(self):
        StudentSessionPlan.objects.create(
            student=self.student,
            session=self.session,
            position=1,
            is_postponed=True,
        )
        self.login(self.teacher)

        response = self.client.get(reverse("student_profile", args=[self.student.id]))

        self.assertEqual(
            [plan.session for plan in response.context["postponed_sessions"]],
            [self.session],
        )

    def test_a_sequence_of_another_class_stays_out_of_the_profile(self):
        other = self.make_sequence(status="VALIDEE", name="Hors classe")
        StudentSequencePlan.objects.create(
            student=self.student,
            sequence=other,
            position=1,
            is_postponed=True,
        )
        self.login(self.teacher)

        response = self.client.get(reverse("student_profile", args=[self.student.id]))

        self.assertEqual(list(response.context["postponed_sequences"]), [])

    def test_the_profile_states_when_nothing_is_postponed(self):
        self.login(self.teacher)

        response = self.client.get(reverse("student_profile", args=[self.student.id]))

        self.assertContains(response, "Rien n'est en attente.")

    def test_the_profile_counts_the_attempts(self):
        Result.objects.create(
            student=self.student, activity=self.quiz, score=1, max_score=2
        )
        Result.objects.create(
            student=self.student, activity=self.quiz, score=2, max_score=2
        )
        self.login(self.teacher)

        response = self.client.get(reverse("student_profile", args=[self.student.id]))

        self.assertEqual(response.context["attempt_count"], 2)
        self.assertContains(response, "Tentatives")

    def test_the_profile_no_longer_shows_the_detailed_history(self):
        self.login(self.teacher)

        response = self.client.get(reverse("student_profile", args=[self.student.id]))

        self.assertNotContains(response, "Historique des quiz")

    def test_the_profile_sends_a_suggestion_to_the_student(self):
        self.login(self.teacher)

        response = self.client.post(
            reverse("student_profile", args=[self.student.id]),
            {"activity": self.quiz.id, "message": "À revoir avant le contrôle."},
        )

        self.assertRedirects(
            response, reverse("student_profile", args=[self.student.id])
        )
        suggestion = Suggestion.objects.get()
        self.assertEqual(
            (suggestion.teacher, suggestion.student),
            (self.teacher, self.student),
        )

    def test_the_profile_refuses_an_activity_the_student_cannot_open(self):
        ActivitySelection.objects.filter(activity=self.quiz).update(is_used=False)
        self.login(self.teacher)

        response = self.client.post(
            reverse("student_profile", args=[self.student.id]),
            {"activity": self.quiz.id, "message": "À revoir."},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Suggestion.objects.exists())

    def test_the_profile_hides_an_activity_of_a_postponed_sequence(self):
        StudentSequencePlan.objects.create(
            student=self.student,
            sequence=self.sequence,
            position=1,
            is_postponed=True,
        )
        self.login(self.teacher)

        response = self.client.get(reverse("student_profile", args=[self.student.id]))

        self.assertNotIn(
            self.quiz,
            response.context["form"].fields["activity"].queryset,
        )

    def test_the_results_page_refuses_an_activity_the_student_cannot_open(self):
        ActivitySelection.objects.filter(activity=self.quiz).update(is_used=False)
        self.login(self.teacher)

        response = self.client.post(
            reverse("student_results", args=[self.student.id]),
            {"activity": self.quiz.id, "message": "À revoir."},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Suggestion.objects.exists())

    def test_the_results_page_shows_activities_in_a_two_column_accordion(self):
        Result.objects.create(
            student=self.student,
            activity=self.quiz,
            score=1,
            max_score=2,
        )
        self.login(self.teacher)

        response = self.client.get(
            reverse("student_results", args=[self.student.id])
        )

        self.assertContains(response, "studentActivitiesAccordion")
        self.assertContains(response, "row-cols-lg-2")
        self.assertContains(response, self.quiz.title)
        self.assertContains(response, "1 / 2")

    def test_the_teacher_can_open_a_submitted_whiteboard(self):
        whiteboard = Activity.objects.create(
            title="Tableau de test",
            activity_type="WHITEBOARD",
        )
        WhiteboardSubmission.objects.create(
            student=self.student,
            activity=whiteboard,
            snapshot={
                "document": {
                    "store": {
                        "shape:1": {"typeName": "shape", "type": "geo"}
                    }
                }
            },
        )
        Result.objects.create(
            student=self.student,
            activity=whiteboard,
            score=1,
            max_score=1,
        )
        self.login(self.teacher)
        url = reverse(
            "teacher_whiteboard",
            args=[self.student.id, whiteboard.id],
        )

        results_page = self.client.get(
            reverse("student_results", args=[self.student.id])
        )
        response = self.client.get(url)

        self.assertContains(results_page, url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="react-whiteboard-viewer-root"')
        self.assertContains(response, "whiteboard-snapshot-data")

    def test_another_teacher_cannot_open_the_whiteboard(self):
        whiteboard = Activity.objects.create(
            title="Tableau de test",
            activity_type="WHITEBOARD",
        )
        WhiteboardSubmission.objects.create(
            student=self.student,
            activity=whiteboard,
            snapshot={},
        )
        self.login(self.other_teacher)

        response = self.client.get(
            reverse(
                "teacher_whiteboard",
                args=[self.student.id, whiteboard.id],
            )
        )

        self.assertEqual(response.status_code, 404)


class StatisticsTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence, self.session, self.quiz = self.make_published_quiz(questions=2)

    def result(self, student, score):
        return Result.objects.create(student=student, activity=self.quiz, score=score, max_score=2)

    def test_student_without_result_has_no_progress(self):
        progress = get_student_global_progress(self.student)
        self.assertFalse(progress["has_results"])
        self.assertEqual(progress["percent"], 0)

    def test_global_progress_uses_points_and_credits(self):
        self.result(self.student, 1)
        progress = get_student_global_progress(self.student)
        self.assertTrue(progress["has_results"])
        self.assertEqual(progress["percent"], 50)
        self.assertEqual(progress["points_earned"], 50)
        self.assertEqual(progress["points_total"], 100)
        self.assertEqual(progress["credits_earned"], 0)
        self.assertEqual(progress["credits_total"], 1)

    def test_sequence_stats_give_mean_min_max_and_count(self):
        self.result(self.student, 2)
        self.result(self.outsider, 1)
        self.assertEqual(compute_sequence_stats(self.sequence), (75.0, 50.0, 100.0, 2))

    def test_sequence_stats_can_be_limited_to_a_class(self):
        self.result(self.student, 2)
        self.result(self.outsider, 0)
        self.assertEqual(compute_sequence_stats(self.sequence, self.classe), (100.0, 100.0, 100.0, 1))

    def test_sequence_without_result_has_empty_stats(self):
        self.assertEqual(compute_sequence_stats(self.sequence), (None, None, None, 0))

    def test_score_does_not_change_when_a_question_is_added_later(self):
        """Rapport 3.8 : le score utilise le nombre actuel de questions, pas max_score."""
        self.result(self.student, 1)  # 1 sur 2 le jour de la tentative
        extra = Question.objects.create(activity=self.quiz, text="Ajoutée après", order=3)
        Choice.objects.create(question=extra, text="oui", is_correct=True)
        progress = get_student_global_progress(self.student)
        self.assertEqual(progress["percent"], 50)

    def test_sequence_stats_do_not_change_when_a_question_is_added_later(self):
        self.result(self.student, 1)
        extra = Question.objects.create(activity=self.quiz, text="Ajoutée après", order=3)
        Choice.objects.create(question=extra, text="oui", is_correct=True)
        self.assertEqual(
            compute_sequence_stats(self.sequence),
            (50.0, 50.0, 50.0, 1),
        )


class StudentDirectoryTests(RevisetechTestCase):
    def test_the_grid_lists_every_student_of_the_teacher(self):
        self.login(self.teacher)
        response = self.client.get(reverse("student_directory"))
        self.assertContains(response, self.student.username)
        self.assertContains(
            response,
            reverse("student_profile", args=[self.student.id]),
        )

    def test_the_directory_shows_the_class_tabs(self):
        self.login(self.teacher)
        response = self.client.get(reverse("student_directory"))
        self.assertEqual(response.context["class_tabs"][0]["label"], "Tous")
        self.assertContains(
            response,
            reverse("class_students", args=[self.classe.id]),
        )

    def test_the_add_button_opens_the_first_class_directly(self):
        self.login(self.teacher)
        response = self.client.get(reverse("student_directory"))
        self.assertContains(
            response,
            f"{reverse('student_enrollment')}?class_id={self.classe.id}",
        )

    def test_the_students_page_lists_the_class_in_a_grid(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("class_students", args=[self.classe.id])
        )
        self.assertContains(response, "Tous")
        self.assertContains(
            response,
            'href="%s"' % reverse("student_profile", args=[self.student.id]),
        )

    def test_the_search_lives_in_a_modal(self):
        self.login(self.teacher)
        response = self.client.get(reverse("student_directory"))
        self.assertContains(response, 'data-bs-target="#studentSearchModal"')
        self.assertContains(response, 'id="studentSearchModal"')
        self.assertContains(response, 'name="q"')

    def test_the_search_filters_the_grid(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("student_directory"), {"q": "stud2"}
        )
        self.assertContains(response, "stud2")
        self.assertNotContains(
            response,
            'href="%s"' % reverse("student_profile", args=[self.student.id]),
        )

    def test_another_teachers_student_stays_out(self):
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        other.students.add(self.outsider)
        self.login(self.teacher)
        response = self.client.get(reverse("student_directory"))
        self.assertNotContains(response, self.outsider.username)


class TeacherResultsTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence, self.session, self.quiz = self.make_published_quiz(questions=2)

    def result(self, student, score):
        return Result.objects.create(
            student=student, activity=self.quiz, score=score, max_score=2
        )

    def test_the_global_page_counts_classes_and_students(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:results"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["classes_count"], 1)
        self.assertEqual(response.context["students_count"], 1)
        self.assertEqual(response.context["students_with_result"], 0)

    def test_activities_per_student_counts_each_activity_once(self):
        self.result(self.student, 1)
        self.result(self.student, 2)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:results"))
        self.assertEqual(response.context["activities_done"], 1)
        self.assertEqual(response.context["activities_per_student"], 1.0)
        self.assertEqual(response.context["active_students"], 1)

    def test_the_average_ignores_students_without_score(self):
        self.classe.students.add(self.outsider)
        self.result(self.student, 1)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:results"))
        self.assertEqual(response.context["general_average"], 50.0)
        self.assertEqual(response.context["students_with_result"], 1)
        self.assertEqual(response.context["students_count"], 2)

    def test_the_median_differs_from_the_average(self):
        third = make_user("stud3", "Élève")
        self.classe.students.add(self.outsider, third)
        self.result(self.student, 0)
        self.result(self.outsider, 0)
        self.result(third, 2)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:results"))
        self.assertEqual(response.context["general_average"], 33.3)
        self.assertEqual(response.context["median"], 0.0)

    def test_the_page_hides_another_teachers_class(self):
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        other.students.add(self.outsider)
        self.result(self.outsider, 2)
        self.result(self.student, 1)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:results"))
        self.assertEqual(response.context["students_count"], 1)
        self.assertEqual(response.context["general_average"], 50.0)

    def test_class_results_page_offers_the_other_classes(self):
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.teacher,
        )
        self.login(self.teacher)
        response = self.client.get(reverse("class_results", args=[self.classe.id]))
        self.assertContains(response, "Toutes")
        self.assertContains(response, reverse("teacher:results"))
        self.assertContains(response, other.name)
        self.assertContains(response, reverse("class_results", args=[other.id]))

    def test_the_class_results_page_hides_the_student_list(self):
        self.result(self.student, 1)
        self.login(self.teacher)
        response = self.client.get(
            reverse("class_results", args=[self.classe.id])
        )
        self.assertNotContains(response, "classResultsAccordion")
        self.assertNotContains(response, "Voir le profil")
        # La modale de suggestion garde la sélection des élèves.
        self.assertContains(response, 'name="students"')

    def test_the_class_page_shows_the_same_cards_as_the_global_page(self):
        self.result(self.student, 1)
        self.login(self.teacher)
        response = self.client.get(reverse("class_results", args=[self.classe.id]))
        self.assertEqual(response.context["stats"]["average"], 50.0)
        self.assertEqual(response.context["stats"]["active_students"], 1)
        self.assertContains(response, "Élèves actifs")
        self.assertContains(response, "Temps par activité")

    def test_the_global_page_offers_a_class_results_menu(self):
        second = Classe.objects.create(
            name="6ème B", level="6ème", specialty="Générale",
            main_teacher=self.teacher,
        )
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:results"))
        self.assertContains(response, "Résultats d'une classe")
        self.assertContains(
            response, reverse("class_results", args=[self.classe.id])
        )
        self.assertContains(
            response, reverse("class_results", args=[second.id])
        )

    def test_the_class_list_address_is_gone(self):
        self.login(self.teacher)
        self.assertEqual(
            self.client.get("/teacher/results/classes/").status_code, 404
        )

    def test_the_class_results_page_links_to_students_and_global_results(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("class_results", args=[self.classe.id])
        )
        self.assertContains(
            response,
            f'{reverse("teacher:student_results_index")}'
            f'?classe={self.classe.id}',
        )
        self.assertContains(
            response, 'href="%s"' % reverse("teacher:results")
        )

    def test_the_student_list_can_be_limited_to_one_class(self):
        other = Classe.objects.create(
            name="6ème B", level="6ème", specialty="Générale",
            main_teacher=self.teacher,
        )
        other.students.add(self.outsider)
        self.login(self.teacher)
        response = self.client.get(
            reverse("teacher:student_results_index"),
            {"classe": other.id},
        )
        self.assertEqual(response.context["students_count"], 1)
        self.assertEqual(response.context["classe"], other)
        self.assertContains(
            response,
            reverse("student_results", args=[self.outsider.id]),
        )
        self.assertNotContains(
            response,
            reverse("student_results", args=[self.student.id]),
        )

    def test_the_student_list_opens_each_students_results(self):
        self.result(self.student, 1)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:student_results_index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("student_results", args=[self.student.id]))
        self.assertEqual(response.context["student_data"][0]["score"], 50.0)

    def test_the_student_list_shows_sequences_average_and_badges(self):
        self.result(self.student, 1)
        Badge.objects.create(student=self.student, sequence=self.sequence)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:student_results_index"))
        progress = response.context["student_data"][0]["progress"]
        self.assertEqual(
            (progress["sequences_done"], progress["sequences_total"], progress["badges"]),
            (1, 1, 1),
        )
        self.assertEqual(progress["percent"], 50)
        self.assertContains(response, "Badges obtenus")

    def test_the_student_page_shows_the_cards_and_the_sequence_chart(self):
        self.result(self.student, 1)
        self.login(self.teacher)
        response = self.client.get(reverse("student_results", args=[self.student.id]))
        self.assertEqual(response.context["stats"]["badges"], 0)
        self.assertEqual(response.context["chart"][0]["percent"], 50)
        self.assertContains(response, "Score par séquence")

    def test_the_student_list_hides_another_teachers_students(self):
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        other.students.add(self.outsider)
        self.result(self.outsider, 2)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:student_results_index"))
        self.assertEqual(response.context["students_count"], 1)
        self.assertNotContains(response, self.outsider.username)

    def test_a_student_cannot_open_the_results_lists(self):
        self.login(self.student)
        self.assertEqual(
            self.client.get(
                reverse("teacher:student_results_index")
            ).status_code,
            403,
        )

    def test_the_class_results_page_reserves_space_for_charts(self):
        self.login(self.teacher)
        response = self.client.get(reverse("class_results", args=[self.classe.id]))
        self.assertContains(response, 'id="detail-charts"')
        self.assertContains(response, "Graphiques détaillés à venir")

    def test_the_student_results_breadcrumbs_stay_in_results(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("student_results", args=[self.student.id])
        )
        breadcrumbs = response.context["breadcrumbs"]
        results_list_url = (
            f"{reverse('teacher:student_results_index')}"
            f"?classe={self.classe.id}"
        )

        self.assertEqual(
            [crumb["label"] for crumb in breadcrumbs],
            [
                "Accueil",
                "Résultats",
                "Par élève",
                self.classe.name,
                "Résultats : stud",
            ],
        )
        self.assertEqual(breadcrumbs[1]["url"], reverse("teacher:results"))
        self.assertEqual(
            breadcrumbs[2]["url"],
            reverse("teacher:student_results_index"),
        )
        self.assertEqual(breadcrumbs[3]["url"], results_list_url)
        self.assertContains(
            response,
            f'href="{results_list_url}"',
        )
        self.assertContains(response, "Retour aux résultats")

    def test_every_student_results_breadcrumb_opens_an_allowed_page(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("student_results", args=[self.student.id])
        )
        urls = [
            crumb["url"]
            for crumb in response.context["breadcrumbs"]
            if crumb["url"]
        ]

        for url in urls:
            with self.subTest(url=url):
                page = self.client.get(url, follow=True)
                self.assertEqual(page.status_code, 200)
                

class NewPreparationTests(RevisetechTestCase):
    def test_the_preparation_page_offers_a_new_preparation(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:preparation"))
        self.assertContains(
            response,
            f'href="{reverse("teacher_preparation_new")}"',
        )

    def test_the_new_preparation_page_lists_only_the_teachers_classes(self):
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        self.login(self.teacher)
        response = self.client.get(reverse("teacher_preparation_new"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.classe.name)
        self.assertNotContains(response, other.name)
        self.assertContains(
            response,
            reverse("class_sequences", args=[self.classe.id]),
        )


class PreparationPageTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.assigned = self.make_sequence(status="VALIDEE", name="Séquence affectée")
        self.session = self.make_session(self.assigned)
        self.classe.sequences.add(self.assigned)

    def test_the_page_lists_the_sequences_assigned_to_the_teacher(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:preparation"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Séquence affectée")
        self.assertNotContains(response, self.classe.name)

    def test_sequences_of_other_teachers_stay_out(self):
        foreign = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        other = self.make_sequence(status="VALIDEE", name="Séquence d'ailleurs")
        foreign.sequences.add(other)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:preparation"))
        self.assertNotContains(response, "Séquence d'ailleurs")
        self.assertNotContains(response, foreign.name)

    def test_an_empty_page_invites_to_choose_a_class(self):
        self.login(self.other_teacher)
        response = self.client.get(reverse("teacher:preparation"))
        self.assertContains(response, "Choisir une classe")

    def test_the_sequences_page_shows_the_work_of_each_class(self):
        self.make_quiz(self.session, title="Quiz de la séquence")
        second = Classe.objects.create(
            name="6ème B", level="6ème", specialty="Générale",
            main_teacher=self.teacher,
        )
        second.students.add(self.outsider)
        second.sequences.add(self.assigned)
        Result.objects.create(
            student=self.student,
            activity=Activity.objects.get(title="Quiz de la séquence"),
            score=1,
            max_score=1,
        )
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:sequences"))
        card = response.context["cards"][0]
        self.assertEqual((card["done_sessions"], card["session_count"]), (0, 1))
        lines = {
            line["classe"].name: (line["worked"], line["total"])
            for line in card["work_lines"]
        }
        self.assertEqual(lines, {"6ème A": (1, 1), "6ème B": (0, 1)})
        self.assertContains(response, "Séances réalisées")
        self.assertContains(response, "1/1")

    def test_the_grid_colours_the_preparation_ratio(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:preparation"))
        tab = response.context["sequence_tabs"][0]
        self.assertEqual((tab["prepared_count"], tab["session_count"]), (0, 1))
        self.assertEqual(tab["prepared_percent"], 0)
        self.assertEqual(tab["readiness_color"], "#dc3545")

        SessionCompletion.objects.create(
            classe=self.classe,
            session=self.session,
            prepared_at=timezone.now(),
        )
        response = self.client.get(reverse("teacher:preparation"))
        tab = response.context["sequence_tabs"][0]
        self.assertEqual(tab["prepared_percent"], 100)
        self.assertEqual(tab["readiness_color"], "#198754")

    def test_the_grid_opens_the_sessions_of_a_sequence(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:preparation"))
        sessions_url = reverse("teacher:preparation_sessions")
        self.assertContains(response, f'{sessions_url}?onglet=sequence-{self.assigned.id}')
        self.assertNotContains(response, "+ Nouvelle préparation")
        tab = response.context["sequence_tabs"][0]
        self.assertEqual((tab["prepared_count"], tab["pending_count"]), (0, 1))

    def test_the_default_tab_lists_the_sessions_to_prepare(self):
        second = self.make_sequence(status="VALIDEE", name="Séquence voisine")
        self.make_session(second)
        self.classe.sequences.add(second)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:preparation_sessions"))
        self.assertEqual(response.context["active_tab"], "a-preparer")
        self.assertEqual(len(response.context["visible_groups"]), 2)
        self.assertContains(
            response,
            reverse("prepare_session", args=[self.classe.id, self.session.id]),
        )

    def test_a_sequence_tab_only_shows_its_own_sessions(self):
        second = self.make_sequence(status="VALIDEE", name="Séquence voisine")
        self.make_session(second, name="Séance voisine")
        self.classe.sequences.add(second)
        self.login(self.teacher)
        response = self.client.get(
            reverse("teacher:preparation_sessions"),
            {"onglet": f"sequence-{self.assigned.id}"},
        )
        groups = response.context["visible_groups"]
        self.assertEqual(response.context["active_tab"], f"sequence-{self.assigned.id}")
        self.assertEqual(len(groups), 1)
        self.assertEqual([row["session"] for row in groups[0]["sessions"]], [self.session])

    def test_the_a_preparer_tab_lists_only_unprepared_sessions(self):
        self.make_session(self.assigned, order=2, name="Séance restante")
        SessionCompletion.objects.create(
            classe=self.classe,
            session=self.session,
            prepared_at=timezone.now(),
        )
        self.login(self.teacher)
        response = self.client.get(
            reverse("teacher:preparation_sessions"),
            {"onglet": "a-preparer"},
        )
        names = [
            row["session"].name
            for group in response.context["visible_groups"]
            for row in group["sessions"]
        ]
        self.assertEqual(names, ["Séance restante"])

    def test_preparing_a_session_takes_it_out_of_a_preparer(self):
        self.login(self.teacher)
        self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id])
        )
        response = self.client.get(
            reverse("teacher:preparation_sessions"),
            {"onglet": "a-preparer"},
        )
        self.assertEqual(response.context["visible_groups"], [])

    def test_an_unknown_tab_falls_back_to_a_preparer(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("teacher:preparation_sessions"),
            {"onglet": "inconnu"},
        )
        self.assertEqual(response.context["active_tab"], "a-preparer")
        self.assertEqual(len(response.context["visible_groups"]), 1)

    def test_the_session_name_opens_the_preparation_from_the_grid(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:preparation_sessions"))
        url = reverse("prepare_session", args=[self.classe.id, self.session.id])
        self.assertContains(response, f"{url}?depuis=preparation")

    def test_the_session_cards_hide_the_classes_and_show_their_state(self):
        second = Classe.objects.create(
            name="2nde C", level="Seconde", specialty="SNT",
            main_teacher=self.teacher,
        )
        second.sequences.add(self.assigned)
        self.login(self.teacher)
        page = reverse("teacher:preparation_sessions")
        tab = {"onglet": f"sequence-{self.assigned.id}"}

        row = self.client.get(page, tab).context["visible_groups"][0]["sessions"][0]
        self.assertEqual((row["prepared_count"], row["class_count"]), (0, 2))
        self.assertFalse(row["ready"])

        self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id])
        )
        row = self.client.get(page, tab).context["visible_groups"][0]["sessions"][0]
        self.assertEqual((row["prepared_count"], row["class_count"]), (1, 2))
        self.assertFalse(row["ready"])
        self.assertContains(self.client.get(page, tab), "En cours")

        self.client.get(
            reverse("prepare_session", args=[second.id, self.session.id])
        )
        response = self.client.get(page, tab)
        self.assertContains(response, "Prête")
        self.assertNotContains(response, self.classe.name)
        self.assertNotContains(response, second.name)

    def test_the_preparation_breadcrumb_replaces_the_class_one(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id]),
            {"depuis": "preparation"},
        )
        labels = [crumb["label"] for crumb in response.context["breadcrumbs"]]
        self.assertEqual(
            labels,
            ["Accueil", "Préparation", self.assigned.name, self.session.name],
        )

    def test_without_origin_the_prepare_page_starts_at_the_classes(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id])
        )
        self.assertEqual(response.context["breadcrumbs"][1]["label"], "Mes Classes")

    def test_reordering_an_activity_keeps_the_preparation_origin(self):
        quiz = self.make_quiz(self.session)
        self.login(self.teacher)
        response = self.client.post(
            reverse("move_activity", args=[self.classe.id, self.session.id, quiz.id, "up"])
            + "?depuis=preparation"
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].endswith("?depuis=preparation"))


class PreparedSessionsTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence, self.session, self.quiz = self.make_published_quiz()

    def test_prepared_sessions_list_only_the_teachers_classes(self):
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        SessionCompletion.objects.create(classe=other, session=self.session)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher_sessions"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.classe.name)
        self.assertContains(response, self.sequence.name)
        self.assertContains(response, self.session.name)
        self.assertContains(
            response,
            reverse("prepare_session", args=[self.classe.id, self.session.id]),
        )
        self.assertNotContains(response, other.name)


class SequenceTrackingTests(RevisetechTestCase):
    """Le suivi des séquences mesure le travail effectif, pas la préparation."""

    def setUp(self):
        super().setUp()
        self.assigned = self.make_sequence(
            status="VALIDEE", name="Séquence suivie"
        )
        self.session = self.make_session(
            self.assigned, order=1, name="Séance suivie"
        )
        self.quiz = self.make_quiz(self.session, title="Quiz suivi")
        self.classe.sequences.add(self.assigned)

    def test_a_completed_session_is_counted_on_the_sequence(self):
        SessionCompletion.objects.create(
            classe=self.classe, session=self.session, is_completed=True
        )
        self.login(self.teacher)
        card = self.client.get(reverse("teacher:sequences")).context["cards"][0]
        self.assertEqual(card["done_sessions"], 1)

    def test_a_worked_activity_makes_the_student_active(self):
        Result.objects.create(
            student=self.student, activity=self.quiz, score=1, max_score=1
        )
        self.login(self.teacher)
        card = self.client.get(reverse("teacher:sequences")).context["cards"][0]
        line = card["work_lines"][0]
        self.assertEqual((line["worked"], line["total"]), (1, 1))

    def test_the_sequence_page_lists_sessions_with_their_classes(self):
        SessionCompletion.objects.create(
            classe=self.classe, session=self.session, is_completed=True
        )
        self.login(self.teacher)
        response = self.client.get(
            reverse("teacher:sequence_sessions", args=[self.assigned.id])
        )
        self.assertEqual(response.status_code, 200)
        card = response.context["cards"][0]
        self.assertEqual(card["session"], self.session)
        self.assertTrue(card["classes"][0]["completed"])
        self.assertContains(response, self.classe.name)
        self.assertContains(
            response,
            reverse(
                "teacher:session_detail",
                args=[self.assigned.id, self.session.id],
            ),
        )

    def test_the_session_page_shows_activities_students_and_inactive(self):
        idle = make_user("sans-travail")
        self.classe.students.add(idle)
        Result.objects.create(
            student=self.student, activity=self.quiz, score=1, max_score=1
        )
        self.login(self.teacher)
        response = self.client.get(
            reverse(
                "teacher:session_detail",
                args=[self.assigned.id, self.session.id],
            )
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["activities_count"], 1)
        row = response.context["student_rows"][0]
        self.assertEqual((row["done"], row["finished"]), (1, True))
        self.assertEqual(
            [student.username for student in response.context["inactive"]],
            [idle.username],
        )
        self.assertContains(response, "Quiz suivi")
        self.assertContains(response, self.student.username)
        self.assertContains(response, "Élèves n’ayant pas travaillé")
        self.assertNotContains(response, "0 élèves")

    def test_a_student_who_stopped_midway_is_marked_in_progress(self):
        self.make_quiz(self.session, title="Quiz restant")
        Result.objects.create(
            student=self.student, activity=self.quiz, score=1, max_score=1
        )
        self.login(self.teacher)
        response = self.client.get(
            reverse(
                "teacher:session_detail",
                args=[self.assigned.id, self.session.id],
            )
        )
        row = response.context["student_rows"][0]
        self.assertEqual((row["done"], row["finished"]), (1, False))
        self.assertEqual(response.context["inactive"], [])
        self.assertContains(response, "En cours")

    def test_another_teachers_sequence_is_not_reachable(self):
        foreign = self.make_sequence(
            status="VALIDEE", name="Séquence d’autrui"
        )
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        other.sequences.add(foreign)
        self.login(self.teacher)
        response = self.client.get(
            reverse("teacher:sequence_sessions", args=[foreign.id])
        )
        self.assertEqual(response.status_code, 404)

    def test_the_sequences_page_hides_the_new_class_button(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:sequences"))
        self.assertTrue(response.context["hide_class_form"])
        self.assertNotContains(response, "+ Nouvelle classe")

    def suggestable_session(self, sequence=None, name="Séance à suggérer"):
        session = self.make_session(
            sequence or self.assigned, order=2, name=name, is_validated=True
        )
        SessionCompletion.objects.create(
            classe=self.classe, session=session, is_included=True
        )
        return session

    def test_the_sequence_page_suggests_a_session_to_a_class(self):
        session = self.suggestable_session()
        self.login(self.teacher)
        url = reverse(
            "teacher:sequence_sessions", args=[self.assigned.id]
        )
        self.assertContains(
            self.client.get(url), 'id="classSuggestionModal"'
        )
        response = self.client.post(
            url,
            {
                "classe": self.classe.id,
                "session": session.id,
                "message": "Revois cette séance.",
            },
        )
        self.assertRedirects(response, url)
        suggestion = Suggestion.objects.get()
        self.assertEqual(
            (suggestion.classe, suggestion.session, suggestion.message),
            (self.classe, session, "Revois cette séance."),
        )

    def test_a_session_of_another_sequence_is_refused(self):
        other = self.make_sequence(status="VALIDEE", name="Autre séquence")
        self.classe.sequences.add(other)
        foreign = self.suggestable_session(other, name="Séance étrangère")
        self.login(self.teacher)
        response = self.client.post(
            reverse("teacher:sequence_sessions", args=[self.assigned.id]),
            {"classe": self.classe.id, "session": foreign.id},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Suggestion.objects.exists())

    def test_the_tracking_pages_never_say_preparation(self):
        self.login(self.teacher)
        urls = [
            reverse("teacher:sequences"),
            reverse("teacher:sequence_sessions", args=[self.assigned.id]),
            reverse(
                "teacher:session_detail",
                args=[self.assigned.id, self.session.id],
            ),
        ]
        for url in urls:
            with self.subTest(url=url):
                labels = [
                    crumb["label"]
                    for crumb in self.client.get(url).context["breadcrumbs"]
                ]
                self.assertNotIn("Préparation", labels)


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