"""Aperçu de l'espace élève par un compte enseignant.

Le compte prévisualisé n'est pas celui qui fait la requête : les vues lisent
l'élève désigné en session, et revérifient à chaque appel qu'il appartient
toujours à une classe du compte.
"""

from apps.accounts.models import User

PREVIEW_KEY = "preview_student"


def set_preview(request, student):
    request.session[PREVIEW_KEY] = student.pk


def clear_preview(request):
    request.session.pop(PREVIEW_KEY, None)


def previewed_student(request):
    """L'élève désigné en session, s'il est toujours dans une classe du compte."""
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


def resolve_subject(request):
    """Le compte dont on lit les données : l'élève prévisualisé, ou soi-même."""
    return previewed_student(request) or request.user