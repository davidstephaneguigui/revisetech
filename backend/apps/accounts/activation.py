from datetime import timedelta
from secrets import token_urlsafe

from django.contrib.auth.hashers import make_password
from django.core.exceptions import PermissionDenied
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