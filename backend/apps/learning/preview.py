"""Aperçu de l'espace élève par un compte privilégié.

Deux modes, jamais simultanés : un élève réel d'une classe que le compte
dirige, ou le catalogue validé pour un compte qui ne dirige aucune classe.
L'autorisation est revérifiée à chaque requête : retirer l'élève de la classe,
ou confier une classe au compte, referme l'aperçu sans nettoyage.
"""

from apps.accounts.decorators import get_user_roles
from apps.accounts.models import User

PREVIEW_KEY = "preview_student"
CATALOGUE_KEY = "preview_catalogue"

# Un élève sans classe ne lit pas le catalogue : son espace vide est la vérité
# de son compte.
CATALOGUE_ROLES = {"Enseignant", "Concepteur", "Régulateur", "Administrateur"}


def set_preview(request, student):
    request.session.pop(CATALOGUE_KEY, None)
    request.session[PREVIEW_KEY] = student.pk


def set_catalogue(request):
    """Active l'élève fictif : le référentiel validé, sans classe."""
    request.session.pop(PREVIEW_KEY, None)
    request.session[CATALOGUE_KEY] = True


def clear_preview(request):
    request.session.pop(PREVIEW_KEY, None)
    request.session.pop(CATALOGUE_KEY, None)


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


def can_preview_catalogue(user):
    """Un compte privilégié qui ne dirige aucune classe : inspecteur, conseiller."""
    if not user.is_authenticated:
        return False
    if user.main_classes.exists():
        return False
    return bool(get_user_roles(user) & CATALOGUE_ROLES)


def is_catalogue(request):
    """Le mode catalogue, revérifié à chaque requête."""
    return bool(
        request.user.is_authenticated
        and request.session.get(CATALOGUE_KEY)
        and can_preview_catalogue(request.user)
    )


def is_preview(request):
    """Un compte consulte l'espace d'un élève sans être cet élève."""
    return previewed_student(request) is not None


def is_read_only(request):
    """Un aperçu ne modifie rien : élève prévisualisé ou catalogue."""
    return is_preview(request) or is_catalogue(request)


def resolve_subject(request):
    """Le compte dont on lit les données : l'élève prévisualisé, ou soi-même."""
    return previewed_student(request) or request.user