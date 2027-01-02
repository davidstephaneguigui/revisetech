"""Teacher space: classes, session preparation, student follow-up."""

from io import BytesIO
from unittest.mock import patch

from django.contrib.messages import get_messages
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from openpyxl import Workbook

from apps.classroom.models import (
    Classe,
)
from apps.learning.models import (
    Result,
)
from apps.testing import RevisetechTestCase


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
        sequence = self.make_sequence(status="VALIDATED")
        self.classe.sequences.add(sequence)
        self.login(self.student)
        response = self.client.get(reverse("api_student_sequences"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([entry["id"] for entry in response.json()], [sequence.id])

    def test_teacher_cannot_enroll_a_staff_account_with_the_same_name(self):
        self.other_teacher.username = "profvoisin"
        self.other_teacher.first_name = "Prof"
        self.other_teacher.last_name = "Voisin"
        self.other_teacher.save()
        self.login(self.teacher)

        self.client.post(
            reverse("class_students", args=[self.classe.id]),
            {
                "add_student": "1",
                "first_name": "Prof",
                "last_name": "Voisin",
                "email": "prof.voisin@example.org",
            },
        )

        self.assertNotIn(self.other_teacher, self.classe.students.all())
        self.assertTrue(
            self.classe.students.filter(
                username="profvoisin2",
                first_name="Prof",
                last_name="Voisin",
            ).exists()
        )

    def test_teacher_cannot_add_a_student_who_belongs_to_another_class(self):
        """A teacher cannot take a student who already belongs to a class."""
        other_class = Classe.objects.create(
            name="6ème B",
            level="6ème",
            specialty="Générale",
            main_teacher=self.other_teacher,
        )
        self.outsider.username = "elevevoisin"
        self.outsider.first_name = "Élève"
        self.outsider.last_name = "Voisin"
        self.outsider.email = "eleve.voisin@example.org"
        self.outsider.save()
        other_class.students.add(self.outsider)
        self.login(self.teacher)

        response = self.client.post(
            reverse("class_students", args=[self.classe.id]),
            {
                "add_student": "1",
                "first_name": "Élève",
                "last_name": "Voisin",
                "email": "eleve.voisin@example.org",
            },
        )

        self.assertNotIn(self.outsider, self.classe.students.all())
        messages = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertTrue(
            any("appartient déjà à une classe" in message for message in messages)
        )

    def test_teacher_can_add_a_student_who_belongs_to_no_class(self):
        """A classless account can still be added directly."""
        self.outsider.username = "elevelibre"
        self.outsider.first_name = "Élève"
        self.outsider.last_name = "Libre"
        self.outsider.email = "eleve.libre@example.org"
        self.outsider.save()
        self.login(self.teacher)

        self.client.post(
            reverse("class_students", args=[self.classe.id]),
            {
                "add_student": "1",
                "first_name": "Élève",
                "last_name": "Libre",
                "email": "eleve.libre@example.org",
            },
        )

        self.assertIn(self.outsider, self.classe.students.all())

    def test_teacher_creates_a_student_with_a_generated_username(self):
        self.login(self.teacher)

        self.client.post(
            reverse("class_students", args=[self.classe.id]),
            {
                "add_student": "1",
                "username": "identifiant-manuel-ignore",
                "first_name": "Camille",
                "last_name": "Martin",
                "email": "camille.martin@example.org",
            },
        )

        student = self.classe.students.get(username="camillemartin")
        self.assertEqual((student.first_name, student.last_name), ("Camille", "Martin"))
        self.assertFalse(
            self.classe.students.filter(username="identifiant-manuel-ignore").exists()
        )

    def test_the_generated_username_removes_accents_and_cedillas(self):
        self.login(self.teacher)

        self.client.post(
            reverse("class_students", args=[self.classe.id]),
            {
                "add_student": "1",
                "first_name": "François",
                "last_name": "Lefèvre",
                "email": "francois.lefevre@example.org",
            },
        )

        self.assertTrue(
            self.classe.students.filter(
                username="francoislefevre",
                first_name="François",
                last_name="Lefèvre",
            ).exists()
        )

    def test_adding_a_student_requires_first_and_last_name(self):
        self.login(self.teacher)
        initial_count = self.classe.students.count()

        for data in (
            {
                "add_student": "1",
                "first_name": "Camille",
                "email": "camille@example.org",
            },
            {
                "add_student": "1",
                "last_name": "Martin",
                "email": "martin@example.org",
            },
        ):
            with self.subTest(data=data):
                self.client.post(
                    reverse("class_students", args=[self.classe.id]),
                    data,
                )
                self.assertEqual(self.classe.students.count(), initial_count)

    def test_the_enrollment_page_lists_the_class_students(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("student_enrollment"),
            {"class_id": self.classe.id},
        )
        content = response.content.decode()
        self.assertContains(response, 'name="first_name"')
        self.assertContains(response, 'name="last_name"')
        self.assertContains(response, 'name="email"')
        self.assertNotContains(response, 'name="username"')
        self.assertContains(response, "généré automatiquement")
        self.assertLess(
            content.index(self.student.username),
            content.index("Ajouter l’élève"),
        )

    def test_the_enrollment_page_shows_the_add_form(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("student_enrollment"),
            {"class_id": self.classe.id},
        )
        self.assertNotContains(response, "Élèves déjà dans la classe")
        self.assertNotContains(response, f"<li>{self.student.username}</li>")
        self.assertContains(response, 'name="first_name"')
        self.assertContains(response, 'name="last_name"')
        self.assertContains(response, 'name="email"')
        self.assertNotContains(response, 'name="username"')
        self.assertContains(response, "généré automatiquement")

    def test_adding_a_student_creates_a_provisional_account_and_invites(self):
        mail.outbox = []
        self.login(self.teacher)

        response = self.client.post(
            reverse("class_students", args=[self.classe.id]),
            {
                "add_student": "1",
                "first_name": "Camille",
                "last_name": "Martin",
                "email": "Camille.Martin@example.org",
            },
        )

        self.assertRedirects(
            response,
            reverse("class_students", args=[self.classe.id]),
            fetch_redirect_response=False,
        )
        student = self.classe.students.get(email="camille.martin@example.org")
        self.assertEqual(student.username, "camillemartin")
        self.assertFalse(student.is_active)
        self.assertFalse(student.has_usable_password())
        self.assertTrue(student.groups.filter(name="Élève").exists())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["camille.martin@example.org"])
        self.assertIn(f"/inscription/{student.pk}/", mail.outbox[0].body)

    def test_adding_a_student_rolls_back_when_the_email_fails(self):
        self.login(self.teacher)
        initial_count = self.classe.students.count()
        with patch(
            "apps.accounts.invitations.send_mail",
            side_effect=Exception("SMTP indisponible"),
        ):
            response = self.client.post(
                reverse("class_students", args=[self.classe.id]),
                {
                    "add_student": "1",
                    "first_name": "Camille",
                    "last_name": "Martin",
                    "email": "camille.martin@example.org",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "L’invitation n’a pas pu être envoyée : le serveur de courriel "
            "ne répond pas. Réessaie plus tard.",
            response.context["student_form"].non_field_errors(),
        )
        self.assertContains(response, "n’a pas pu être envoyée")       
        self.assertFalse(
            self.classe.students.filter(email="camille.martin@example.org").exists()
        )
        self.assertEqual(self.classe.students.count(), initial_count)

    def test_csv_import_rolls_back_a_student_when_the_email_fails(self):
        self.login(self.teacher)
        csv_file = SimpleUploadedFile(
            "eleves.csv",
            (
                "prénom;nom;e-mail\n"
                "Lina;Bernard;lina.bernard@example.org\n"
            ).encode("utf-8"),
            content_type="text/csv",
        )
        with patch(
            "apps.accounts.invitations.send_mail",
            side_effect=Exception("SMTP indisponible"),
        ):
            response = self.client.post(
                reverse("import_students_csv", args=[self.classe.id]),
                {"csv_file": csv_file},
            )

        messages = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertTrue(
            any("n’a pas pu être envoyée" in message for message in messages)
        )
        self.assertFalse(self.classe.students.filter(first_name="Lina").exists())

    def test_adding_a_student_requires_a_valid_email(self):
        mail.outbox = []
        self.login(self.teacher)
        initial_count = self.classe.students.count()

        for email in ("", "pas-un-email"):
            with self.subTest(email=email):
                self.client.post(
                    reverse("class_students", args=[self.classe.id]),
                    {
                        "add_student": "1",
                        "first_name": "Camille",
                        "last_name": "Martin",
                        "email": email,
                    },
                )
                self.assertEqual(self.classe.students.count(), initial_count)
        self.assertEqual(mail.outbox, [])

    def test_an_email_used_by_a_staff_account_is_refused(self):
        self.other_teacher.email = "prof@example.org"
        self.other_teacher.save(update_fields=["email"])
        self.login(self.teacher)

        response = self.client.post(
            reverse("class_students", args=[self.classe.id]),
            {
                "add_student": "1",
                "first_name": "Prof",
                "last_name": "Voisin",
                "email": "prof@example.org",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("email", response.context["student_form"].errors)
        self.assertNotIn(self.other_teacher, self.classe.students.all())

    def test_the_profile_offers_to_resend_the_invitation(self):
        mail.outbox = []
        self.login(self.teacher)
        self.client.post(
            reverse("class_students", args=[self.classe.id]),
            {
                "add_student": "1",
                "first_name": "Camille",
                "last_name": "Martin",
                "email": "camille.martin@example.org",
            },
        )
        student = self.classe.students.get(email="camille.martin@example.org")
        mail.outbox = []

        page = self.client.get(reverse("student_profile", args=[student.pk]))
        self.assertContains(page, "Renvoyer l’invitation par e-mail")

        response = self.client.post(
            reverse("resend_student_invitation", args=[student.pk])
        )

        self.assertRedirects(
            response,
            reverse("student_profile", args=[student.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["camille.martin@example.org"])

    def test_a_teacher_cannot_resend_an_invitation_for_another_class(self):
        mail.outbox = []
        self.login(self.teacher)

        response = self.client.post(
            reverse("resend_student_invitation", args=[self.outsider.pk])
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(mail.outbox, [])

    def test_an_active_student_profile_hides_the_resend_button(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("student_profile", args=[self.student.pk])
        )
        self.assertNotContains(response, "Renvoyer l’invitation par e-mail")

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
            "Le fichier CSV doit contenir une colonne « username » ou "
            "« identifiant », ou les colonnes prénom, nom et e-mail.",
            messages,
        )
        self.assertFalse(self.classe.students.filter(pk=self.outsider.pk).exists())

    def test_xlsx_import_preserves_leading_zeros_in_username(self):
        """Verify that an Excel upload preserves student identifiers and names."""
        self.login(self.teacher)
        workbook = Workbook()
        workbook.active.append(["Identifiant", "Prénom", "Nom", "E-mail"])
        workbook.active.append(
            ["00123", "Camille", "Martin", "camille.martin@example.org"]
        )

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
        workbook.active.append(["Identifiant", "Prénom", "Nom", "E-mail"])
        workbook.active.append(
            [None, "Élodie", "Noël", "elodie.noel@example.org"]
        )

        with BytesIO() as buffer:
            workbook.save(buffer)
            uploaded_file = SimpleUploadedFile("eleves.xlsx", buffer.getvalue())

        url = reverse("import_students_csv", args=[self.classe.id])
        self.client.post(url, {"csv_file": uploaded_file})

        student = self.classe.students.get(username="elodienoel")
        self.assertEqual(student.first_name, "Élodie")
        self.assertEqual(student.last_name, "Noël")
        self.assertFalse(student.is_active)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["elodie.noel@example.org"])

    def test_csv_import_creates_a_provisional_student_and_invites(self):
        mail.outbox = []
        self.login(self.teacher)
        csv_file = SimpleUploadedFile(
            "eleves.csv",
            (
                "prénom;nom;e-mail\n"
                "Lina;Bernard;lina.bernard@example.org\n"
            ).encode("utf-8"),
            content_type="text/csv",
        )

        self.client.post(
            reverse("import_students_csv", args=[self.classe.id]),
            {"csv_file": csv_file},
        )

        student = self.classe.students.get(email="lina.bernard@example.org")
        self.assertFalse(student.is_active)
        self.assertFalse(student.has_usable_password())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["lina.bernard@example.org"])

    def test_csv_import_refuses_a_new_student_without_email(self):
        mail.outbox = []
        self.login(self.teacher)
        csv_file = SimpleUploadedFile(
            "eleves.csv",
            "prénom;nom;e-mail\nLina;Bernard;\n".encode("utf-8"),
            content_type="text/csv",
        )

        self.client.post(
            reverse("import_students_csv", args=[self.classe.id]),
            {"csv_file": csv_file},
        )

        self.assertFalse(
            self.classe.students.filter(first_name="Lina").exists()
        )
        self.assertEqual(mail.outbox, [])

    def test_xlsx_import_requires_an_email_column(self):
        self.login(self.teacher)
        workbook = Workbook()
        workbook.active.append(["Identifiant", "Prénom", "Nom"])
        workbook.active.append([None, "Élodie", "Noël"])

        with BytesIO() as buffer:
            workbook.save(buffer)
            uploaded_file = SimpleUploadedFile("eleves.xlsx", buffer.getvalue())

        response = self.client.post(
            reverse("import_students_csv", args=[self.classe.id]),
            {"csv_file": uploaded_file},
        )

        messages = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertTrue(any("E-mail" in message for message in messages))
        self.assertFalse(
            self.classe.students.filter(first_name="Élodie").exists()
        )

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
        sequence = self.make_sequence(status="VALIDATED", name="Séquence de classe")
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
        sequence = self.make_sequence(status="VALIDATED", name="Séquence suivie")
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

