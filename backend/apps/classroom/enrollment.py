from django.contrib.auth.models import Group
from django.db import transaction


@transaction.atomic
def enroll_student(classe, student):
    """Add an eligible student to the class and to the student group."""
    student_group, _ = Group.objects.get_or_create(name="Élève")
    student.groups.add(student_group)
    classe.students.add(student)


def is_enrolled_in_another_class(classe, student):
    """Whether the student already belongs to a class other than this one."""
    return student.student_classes.exclude(pk=classe.pk).exists()
