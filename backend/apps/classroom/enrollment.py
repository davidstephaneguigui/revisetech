from unicodedata import normalize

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


@transaction.atomic
def enroll_student(classe, student):
    """Add an eligible student to the class and to the student group."""
    student_group, _ = Group.objects.get_or_create(name="Élève")
    student.groups.add(student_group)
    classe.students.add(student)


def is_enrolled_in_another_class(classe, student):
    """Whether the student already belongs to a class other than this one."""
    return student.student_classes.exclude(pk=classe.pk).exists()
