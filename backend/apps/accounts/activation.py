from datetime import timedelta
from secrets import token_urlsafe

from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from .decorators import can_enroll_as_student
from .models import StudentActivation, User


@transaction.atomic
def issue_student_activation(teacher, student_id):
    """Issue a first-login code for an eligible student in the teacher's class."""
    student = get_object_or_404(User.objects.select_for_update(), pk=student_id)

    if not student.student_classes.filter(main_teacher=teacher).exists():
        raise PermissionDenied("Cet élève ne fait pas partie de vos classes.")

    if (
        not student.is_active
        or student.has_usable_password()
        or not can_enroll_as_student(student)
        or not student.groups.filter(name="Élève").exists()
    ):
        raise PermissionDenied("Ce compte ne peut pas être activé par ce parcours.")

    code = token_urlsafe(16)
    StudentActivation.objects.update_or_create(
        student=student,
        defaults={
            "code_hash": make_password(code),
            "expires_at": timezone.now() + timedelta(days=7),
        },
    )
    return code


@transaction.atomic
def activate_student_account(username, code, new_password):
    """Set the student's first password and consume the activation code."""
    invalid_code = "L’identifiant ou le code provisoire est invalide ou expiré."

    student = User.objects.select_for_update().filter(username=username).first()
    if (
        student is None
        or not student.is_active
        or student.has_usable_password()
        or not can_enroll_as_student(student)
        or not student.groups.filter(name="Élève").exists()
        or not student.student_classes.exists()
    ):
        raise ValidationError(invalid_code)

    activation = StudentActivation.objects.filter(student=student).first()
    if (
        activation is None
        or activation.expires_at <= timezone.now()
        or not check_password(code, activation.code_hash)
    ):
        raise ValidationError(invalid_code)

    validate_password(new_password, user=student)

    student.set_password(new_password)
    student.save(update_fields=["password"])
    activation.delete()