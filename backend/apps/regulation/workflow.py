from django.core.exceptions import PermissionDenied
from django.utils.translation import gettext as _

from apps.regulation.models import ReviewAction

# Dictionnaire des transitions autorisées
# Format : "action": (statuts_de_depart, statut_d_arrivee, role_requis)
# Lot 1 : traduction littérale des anciens codes vers les quatre états.
# La réécriture complète de cette table est le lot 2.
TRANSITIONS = {
    "submit_content": ({"EN_COURS"}, "SOUMISE", "Concepteur"),
    "validate_content": ({"SOUMISE"}, "VALIDEE", "Régulateur"),
    "reject_content": ({"SOUMISE", "EN_COURS"}, "EN_COURS", "Régulateur"),
    "publish": ({"VALIDEE"}, "VALIDEE", "Régulateur"),
    "unpublish": ({"VALIDEE"}, "EN_COURS", "Régulateur"),
}


def has_content_in_every_session(sequence):
    """Check that the sequence has at least one session and no empty sessions."""
    sessions = sequence.sessions.all()
    return sessions.exists() and not sessions.filter(activities__isnull=True).exists()


def apply(sequence, action, user, comment="", reason="OTHER"):
    """
    Apply a transition to a sequence.
    Verifies permissions, current status, and updates the cascade (sessions/activities).
    Also records the action in the history (ReviewAction).
    """
    if action not in TRANSITIONS:
        raise ValueError(f"Action inconnue : {action}")

    sources, target, required_role = TRANSITIONS[action]

    # 1. Vérification du rôle (en tenant compte de la hiérarchie)
    from apps.accounts.decorators import get_user_roles
    
    user_roles = get_user_roles(user)
    if required_role not in user_roles:
        raise PermissionDenied(_("You do not have the required role for this action."))

    # 2. Vérification du statut actuel
    if sequence.status not in sources:
        raise ValueError(_(f"Impossible transition from the status {sequence.status}."))

    if (
        action == "submit_content"
        and sequence.status == "EN_COURS"
        and not has_content_in_every_session(sequence)
    ):
        raise ValueError(
            _("Ajoutez au moins une séance et une activité dans chaque séance avant de soumettre la séquence.")
        )

    # 3. Mise à jour du statut de la séquence
    sequence.status = target
    if comment and action in ["validate_content"]:
        sequence.regulator_comment = comment
    sequence.save()

    # 4. Cascade sur les séances et activités
    if action == "publish":
        for session in sequence.sessions.all():
            session.status = 'PUBLISHED'
            session.save()
            for activity in session.activities.all():
                activity.status = 'PUBLISHED'
                activity.save()
                
    elif action == "unpublish":
        for session in sequence.sessions.all():
            session.status = 'DRAFT'
            session.save()
            for activity in session.activities.all():
                if not activity.is_local:
                    activity.status = 'DRAFT'
                    activity.save()

    # 5. Enregistrement de l'historique
    ReviewAction.objects.create(
        sequence=sequence, 
        user=user, 
        action_type=action.upper(), 
        comment=comment,
        reason=reason
    )

    return sequence