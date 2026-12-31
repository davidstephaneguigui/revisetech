from itertools import count
from unicodedata import normalize

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import transaction


def student_username(first_name, last_name):
    """Build the prenomnom identifier without accents, punctuation or spaces."""
    name = f"{first_name}{last_name}".lower()
    name = name.replace("œ", "oe").replace("æ", "ae")
    return "".join(
        char for char in normalize("NFKD", name)
        if char.isascii() and char.isalnum()
    )[:150]


def unique_student_username(first_name, last_name):
    """Return the first free identifier derived from the names."""
    base = student_username(first_name, last_name)
    if not base:
        return ""
    user_model = get_user_model()
    for index in count(1):
        suffix = "" if index == 1 else str(index)
        candidate = base[:150 - len(suffix)] + suffix
        if not user_model.objects.filter(username=candidate).exists():
            return candidate
    return ""


def find_student_by_email(email):
    """Return the account using this e-mail address, if any."""
    return get_user_model().objects.filter(email__iexact=email.strip()).first()


@transaction.atomic
def enroll_student(classe, student):
    """Add an eligible student to the class and to the student group."""
    student_group, _ = Group.objects.get_or_create(name="Élève")
    student.groups.add(student_group)
    classe.students.add(student)


@transaction.atomic
def provision_student(classe, first_name, last_name, email, username=None):
    """Create an inactive provisional student and enroll it in the class."""
    email = email.strip().lower()
    username = username or unique_student_username(first_name, last_name)
    student = get_user_model()(
        username=username,
        email=email,
        first_name=first_name,
        last_name=last_name,
        is_active=False,
    )
    student.set_unusable_password()
    student.save()
    enroll_student(classe, student)
    return student


def is_enrolled_in_another_class(classe, student):
    """Whether the student already belongs to a class other than this one."""
    return student.student_classes.exclude(pk=classe.pk).exists()