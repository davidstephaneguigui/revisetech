"""Preview of the student space by a privileged account.

Two modes, never simultaneous: a real student from a class the account leads, or the validated catalogue for an account that leads no class. Permission is checked again on every request: removing the student from the class, or giving a class to the account, closes the preview without cleanup.
"""

from apps.accounts.decorators import get_user_roles
from apps.accounts.models import User

PREVIEW_KEY = "preview_student"
CATALOGUE_KEY = "preview_catalogue"

# A student without a class does not read the catalogue: their empty space is the truth
# of their account.
CATALOGUE_ROLES = {"Enseignant", "Concepteur", "Régulateur", "Administrateur"}


def set_preview(request, student):
    request.session.pop(CATALOGUE_KEY, None)
    request.session[PREVIEW_KEY] = student.pk


def set_catalogue(request):
    """Activate the fictitious student: the validated catalogue, without a class."""
    request.session.pop(PREVIEW_KEY, None)
    request.session[CATALOGUE_KEY] = True


def clear_preview(request):
    request.session.pop(PREVIEW_KEY, None)
    request.session.pop(CATALOGUE_KEY, None)


def previewed_student(request):
    """The student designated in the session, if still in one of the account's classes."""
    if not request.user.is_authenticated:
        return None
    student_id = request.session.get(PREVIEW_KEY)
    if not student_id:
        return None
    return (
        User.objects.filter(
            pk=student_id,
            student_classes__main_teacher=request.user,
        )
        .distinct()
        .first()
    )


def can_preview_catalogue(user):
    """A privileged account that leads no class: inspector, counsellor."""
    if not user.is_authenticated:
        return False
    if user.main_classes.exists():
        return False
    return bool(get_user_roles(user) & CATALOGUE_ROLES)


def is_catalogue(request):
    """Catalogue mode, checked again on every request."""
    return bool(
        request.user.is_authenticated
        and request.session.get(CATALOGUE_KEY)
        and can_preview_catalogue(request.user)
    )


def is_preview(request):
    """An account views a student's space without being that student."""
    return previewed_student(request) is not None


def is_read_only(request):
    """A preview changes nothing: previewed student or catalogue."""
    return is_preview(request) or is_catalogue(request)


def resolve_subject(request):
    """The account whose data is read: the previewed student, or oneself."""
    return previewed_student(request) or request.user