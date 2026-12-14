from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied

# Groupes attribués par défaut à la création d'un compte, selon son rôle.
# Le cumul est explicite : il est écrit en base, plus déduit à la lecture.
ROLE_DEFAULTS = {
    'Administrateur': ['Administrateur', 'Régulateur', 'Concepteur', 'Enseignant', 'Élève'],
    'Régulateur': ['Régulateur', 'Concepteur', 'Enseignant', 'Élève'],
    'Concepteur': ['Concepteur', 'Enseignant', 'Élève'],
    'Enseignant': ['Enseignant', 'Élève'],
    'Élève': ['Élève'],
}

def default_roles(role_name):
    """Groupes à attribuer à un compte créé avec ce rôle."""
    return ROLE_DEFAULTS.get(role_name, [role_name])

def get_user_roles(user):
    """Rôles stockés sur le compte, sans déduction."""
    if not user.is_authenticated:
        return set()
    return set(user.groups.values_list('name', flat=True))

# Du plus large au plus étroit : le compte lit son rôle le plus haut.
ROLE_PRIORITY = ('Administrateur', 'Régulateur', 'Concepteur', 'Enseignant', 'Élève')

# Page d'entrée de chaque espace : sa grille de tuiles, ou l'admin.
PRIMARY_SPACES = {
    'Administrateur': 'admin:index',
    'Régulateur': 'regulator_space_home',
    'Concepteur': 'designer_space_home',
    'Enseignant': 'teacher_space_home',
    'Élève': 'student_home',
}

# Préfixes d'URL : l'espace courant se lit dans l'adresse de la page.
SPACE_PREFIXES = (
    ('/designer/', 'Concepteur'),
    ('/teacher/', 'Enseignant'),
    ('/eleve/', 'Élève'),
    ('/regulation/', 'Régulateur'),
    ('/admin/', 'Administrateur'),
)


def primary_role(user):
    """Libellé du rôle le plus haut porté par le compte."""
    if not user.is_authenticated:
        return ''
    roles = get_user_roles(user)
    for role in ROLE_PRIORITY:
        if role in roles:
            return role
    return 'Administrateur'


def home_url_name(space):
    """Nom d'URL de l'accueil d'un espace."""
    return PRIMARY_SPACES.get(space, 'dashboard_home')


def primary_space(user):
    """Nom d'URL de l'espace principal du compte."""
    return home_url_name(primary_role(user))


def space_from_path(path):
    """Espace dont l'URL porte le préfixe, ou None hors des espaces."""
    for prefix, space in SPACE_PREFIXES:
        if path.startswith(prefix):
            return space
    return None


def can_enroll_as_student(user):
    """Return whether the account can be enrolled in a class as a student."""
    return (
        user.is_authenticated
        and not user.is_staff
        and 'Enseignant' not in get_user_roles(user)
    )


def is_student(user):
    """Return whether the account is a student and holds no higher role."""
    return (
        user.is_authenticated
        and not user.is_staff
        and primary_role(user) == 'Élève'
    )


def role_required(allowed_roles):
    """
    Decorator for views that checks whether a user has a specific role,
    taking role hierarchy into account.
    """
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            
            user_roles = get_user_roles(request.user)
            
            # If the user has at least one of the allowed roles (direct or inherited)
            if any(role in user_roles for role in allowed_roles):
                return view_func(request, *args, **kwargs)
                
            raise PermissionDenied
        return _wrapped_view
    return decorator


# --- Shorthand Decorators for easier reading ---
is_teacher = role_required(['Enseignant'])
is_designer = role_required(['Concepteur'])
is_regulator = role_required(['Régulateur'])
