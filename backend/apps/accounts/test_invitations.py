import re
from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import RequestFactory, SimpleTestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.invitations import (
    activate_invited_student,
    invite_student,
)
from apps.accounts.models import StudentInvitation, User
from apps.testing import RevisetechTestCase

STRONG_PASSWORD = "Binaire2026x"


def provisional_student(
    username="camillemartin",
    email="camille@example.org",
):
    student = User.objects.create_user(
        username=username,
        email=email,
        first_name="Camille",
        last_name="Martin",
        is_active=False,
    )
    student.set_unusable_password()
    student.save(update_fields=["password", "is_active"])
    return student


def invitation_path(message):
    match = re.search(r"http://testserver(/inscription/\d+/[^\s]+)", message.body)
    return match.group(1)


class PasswordRuleTests(SimpleTestCase):
    def test_a_compliant_password_is_accepted(self):
        from django.contrib.auth.password_validation import validate_password

        validate_password(STRONG_PASSWORD)

    def test_a_short_password_is_refused(self):
        from django.contrib.auth.password_validation import validate_password

        with self.assertRaises(ValidationError):
            validate_password("Binaire26")

    def test_fewer_than_two_digits_is_refused(self):
        from django.contrib.auth.password_validation import validate_password

        with self.assertRaisesMessage(ValidationError, "deux chiffres"):
            validate_password("BinaireUnSeul1")

    def test_a_password_without_uppercase_is_refused(self):
        from django.contrib.auth.password_validation import validate_password

        with self.assertRaisesMessage(ValidationError, "une majuscule"):
            validate_password("binaire2026x")


class InvitationFlowTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.request = RequestFactory().post("/")
        self.student = provisional_student()
        mail.outbox = []

    def invite(self):
        invite_student(self.request, self.student)
        return invitation_path(mail.outbox[-1])

    def test_invite_sends_one_email_with_a_hashed_token(self):
        invitation = invite_student(self.request, self.student)

        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["camille@example.org"])
        self.assertEqual(message.from_email, settings.DEFAULT_FROM_EMAIL)
        self.assertIn("Active ton compte Revisetech", message.subject)
        self.assertIn(self.student.username, message.body)
        path = invitation_path(message)
        token = path.rstrip("/").split("/")[-1]
        self.assertNotIn(token, invitation.token_hash)
        self.assertGreater(invitation.expires_at, timezone.now())

    def test_a_valid_link_opens_the_password_form(self):
        path = self.invite()
        response = self.client.get(path)

        self.assertEqual(response.status_code, 200)    
        self.assertContains(response, "Activer mon compte")
        self.assertContains(response, 'name="new_password1"')
        self.assertContains(response, "Ton identifiant est")
        self.assertNotContains(response, "invalide ou expiré")

    def test_a_strong_password_activates_the_account_once(self):
        path = self.invite()
        response = self.client.post(
            path,
            {
                "new_password1": STRONG_PASSWORD,
                "new_password2": STRONG_PASSWORD,
            },
        )

        self.assertRedirects(
            response,
            reverse("login"),
            fetch_redirect_response=False,
        )
        self.student.refresh_from_db()
        self.assertTrue(self.student.is_active)
        self.assertTrue(self.student.check_password(STRONG_PASSWORD))
        self.assertFalse(
            StudentInvitation.objects.filter(student=self.student).exists()
        )

        reused = self.client.get(path)
        self.assertContains(reused, "invalide ou expiré")

    def test_a_weak_password_is_refused(self):
        path = self.invite()
        response = self.client.post(
            path,
            {
                "new_password1": "binaire2026x",
                "new_password2": "binaire2026x",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Le mot de passe doit contenir au moins une majuscule.",
        )
        response = self.client.post(
            path,
            {
                "new_password1": "BinaireUnSeul1",
                "new_password2": "BinaireUnSeul1",
            },
        )
        self.assertContains(
            response,
            "Le mot de passe doit contenir au moins deux chiffres.",
        )        
        self.student.refresh_from_db()
        self.assertFalse(self.student.is_active)
        self.assertTrue(
            StudentInvitation.objects.filter(student=self.student).exists()
        )

    def test_mismatched_passwords_are_refused(self):
        path = self.invite()
        response = self.client.post(
            path,
            {
                "new_password1": STRONG_PASSWORD,
                "new_password2": "Binaire2026y",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.student.refresh_from_db()
        self.assertFalse(self.student.is_active)

    def test_an_expired_link_is_refused(self):
        path = self.invite()
        StudentInvitation.objects.filter(student=self.student).update(
            expires_at=timezone.now() - timedelta(minutes=1)
        )

        response = self.client.get(path)

        self.assertContains(response, "invalide ou expiré")

    def test_a_wrong_token_is_refused(self):
        path = self.invite().rstrip("/") + "x/"
        response = self.client.get(path)

        self.assertContains(response, "invalide ou expiré")

    def test_resending_replaces_the_previous_link(self):
        first_path = self.invite()
        second_path = self.invite()

        self.assertEqual(len(mail.outbox), 2)
        self.assertNotEqual(first_path, second_path)
        self.assertContains(self.client.get(first_path), "invalide ou expiré")
        self.assertContains(self.client.get(second_path), 'name="new_password1"')

    def test_an_active_account_cannot_be_invited_again(self):
        self.student.is_active = True
        self.student.save(update_fields=["is_active"])

        with self.assertRaisesMessage(ValidationError, "déjà actif"):
            invite_student(self.request, self.student)

    def test_the_service_refuses_a_weak_password(self):
        self.invite()
        token = invitation_path(mail.outbox[-1]).rstrip("/").split("/")[-1]

        with self.assertRaises(ValidationError):
            activate_invited_student(self.student.pk, token, "binaire2026x")

        self.student.refresh_from_db()
        self.assertFalse(self.student.is_active)

    def test_an_unknown_student_link_is_refused(self):
        response = self.client.get(
            reverse("student_invitation", args=[999999, "jeton"])
        )

        self.assertContains(response, "invalide ou expiré")

    def test_a_mail_failure_rolls_back_the_invitation(self):
        with patch(
            "apps.accounts.invitations.send_mail",
            side_effect=Exception("SMTP indisponible"),
        ):
            with self.assertRaisesMessage(ValidationError, "n’a pas pu être envoyée"):
                invite_student(self.request, self.student)

        self.assertFalse(
            StudentInvitation.objects.filter(student=self.student).exists()
        )
        self.student.refresh_from_db()
        self.assertEqual(self.student.email, "camille@example.org")