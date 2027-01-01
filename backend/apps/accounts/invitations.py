"""Create e-mail invitations and activate provisional student accounts."""
from datetime import timedelta
from secrets import token_urlsafe

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from .models import StudentInvitation, User

INVITATION_LIFETIME = timedelta(hours=72)
INVALID_INVITATION_MESSAGE = "Le lien d’invitation est invalide ou expiré."


def invitation_is_valid(invitation, token):
    """Return whether the token opens a pending, unexpired invitation."""
    return bool(
        invitation is not None
        and invitation.expires_at > timezone.now()
        and check_password(token, invitation.token_hash)
    )


@transaction.atomic
def invite_student(request, student, email=None):
    """Issue a fresh invitation for a provisional student and e-mail it."""
    email = (email if email is not None else student.email or "").strip().lower()
    if not email:
        raise ValidationError("L’adresse e-mail est obligatoire.")
    try:
        validate_email(email)
    except ValidationError as error:
        raise ValidationError("L’adresse e-mail n’est pas valide.") from error
    if student.is_active or student.has_usable_password():
        raise ValidationError("Ce compte est déjà actif.")

    token = token_urlsafe(32)
    invitation, _ = StudentInvitation.objects.update_or_create(
        student=student,
        defaults={
            "email": email,
            "token_hash": make_password(token),
            "expires_at": timezone.now() + INVITATION_LIFETIME,
        },
    )
    if student.email != email:
        student.email = email
        student.save(update_fields=["email"])

    link = request.build_absolute_uri(
        reverse("student_invitation", args=[student.pk, token])
    )
    body = render_to_string(
        "accounts/emails/student_invitation.txt",
        {"student": student, "link": link, "hours": 72},
    )
    try:
        send_mail(
            "Active ton compte Revisetech",
            body,
            settings.DEFAULT_FROM_EMAIL,
            [email],
        )
    except Exception as error:
        raise ValidationError(
            "L’invitation n’a pas pu être envoyée : le serveur de courriel "
            "ne répond pas. Réessaie plus tard."
        ) from error
    return invitation


@transaction.atomic
def activate_invited_student(student_id, token, new_password):
    """Set the password, activate the account and consume the invitation."""
    student = User.objects.select_for_update().filter(pk=student_id).first()
    invitation = None
    if student is not None:
        invitation = (
            StudentInvitation.objects.select_for_update()
            .filter(student=student)
            .first()
        )
    if (
        student is None
        or student.is_active
        or student.has_usable_password()
        or not invitation_is_valid(invitation, token)
    ):
        raise ValidationError(INVALID_INVITATION_MESSAGE)

    validate_password(new_password, user=student)
    student.set_password(new_password)
    student.is_active = True
    student.save(update_fields=["password", "is_active"])
    invitation.delete()
    return student