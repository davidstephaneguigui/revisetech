from django.core.exceptions import PermissionDenied
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.pedagogy.models import ArchiveReason, SequenceStatus, SessionActivity
from apps.regulation.models import ReviewAction

# Allowed transitions dictionary
# Format : "action": (statuts_de_depart, statut_d_arrivee, role_requis)
# A role_requis of None means an automatic action, without a user.
TRANSITIONS = {
    "submit_content": ({"DRAFT"}, "SUBMITTED", "Concepteur"),
    "cancel_submission": ({"SUBMITTED"}, "DRAFT", "Concepteur"),
    "request_second_review": ({"SUBMITTED"}, "SUBMITTED", "Régulateur"),
    "validate_content": ({"SUBMITTED"}, "VALIDATED", "Régulateur"),
    "reject_content": ({"SUBMITTED"}, "ARCHIVED", "Régulateur"),
    "invalidate_content": ({"VALIDATED"}, "DRAFT", "Régulateur"),
    "abandon": ({"VALIDATED"}, "ARCHIVED", "Régulateur"),
    "auto_archive": ({"SUBMITTED"}, "ARCHIVED", None),
}
# Archive reason, derived from the action.
# Do not confuse with the `reason` parameter of apply(), which describes
# why the regulator refused (ReviewAction.reason).
ARCHIVE_REASONS = {
    "reject_content": ArchiveReason.REJETEE,
    "abandon": ArchiveReason.ABANDONNEE,
    "auto_archive": ArchiveReason.AUTO,
}

def has_content_in_every_session(sequence):
    """Check that the sequence has at least one session and no empty sessions."""
    sessions = sequence.sessions.all()
    return sessions.exists() and not sessions.filter(activities__isnull=True).exists()


def apply(sequence, action, user, comment="", reason="OTHER"):
    """
    Apply a transition to a sequence.
    Verifies the required role and the current status, updates the sequence,
    refreshes its chapter and records the action in the history (ReviewAction).
    """
    if action not in TRANSITIONS:
        raise ValueError(f"Action inconnue : {action}")

    sources, target, required_role = TRANSITIONS[action]

    # 1. Check the role (accounting for the hierarchy)
    # An automatic action has no role: its row is None.
    from apps.accounts.decorators import get_user_roles

    if required_role is not None:
        user_roles = get_user_roles(user)
        if required_role not in user_roles:
            raise PermissionDenied(_("Vous n’avez pas le rôle requis pour cette action."))

    # 2. Check the current status
    if sequence.status not in sources:
        raise ValueError(
            _("Transition impossible depuis le statut « %(status)s ».")
            % {"status": sequence.status}
        )

    if (
        action == "submit_content"
        and sequence.status == "DRAFT"
        and not has_content_in_every_session(sequence)
    ):
        raise ValueError(
            _("Ajoutez au moins une séance et une activité dans chaque séance avant de soumettre la séquence.")
        )

    if action == "request_second_review" and sequence.creator_id == user.pk:
        raise PermissionDenied(
            _("Vous ne pouvez pas demander un second avis sur votre propre séquence.")
        )

    if action == "validate_content":
        if sequence.creator_id == user.pk:
            raise PermissionDenied(
                _("Vous ne pouvez pas valider votre propre séquence. Un autre régulateur doit intervenir.")
            )
        if sequence.needs_second_review and sequence.first_regulator_id == user.pk:
            raise PermissionDenied(_("Un autre régulateur doit donner le second avis."))

    # 3. Update the sequence status
    previous = sequence.status
    sequence.status = target
    if comment and action in ["validate_content"]:
        sequence.regulator_comment = comment

    if target == SequenceStatus.VALIDATED:
        sequence.has_unreviewed_changes = False

    if target != previous:
        now = timezone.now()
        sequence.submitted_at = now if target == SequenceStatus.SUBMITTED else None
        sequence.validated_at = now if target == SequenceStatus.VALIDATED else None
        sequence.archived_at = now if target == SequenceStatus.ARCHIVED else None
        if target == SequenceStatus.ARCHIVED:
            sequence.archive_reason = ARCHIVE_REASONS[action]

    sequence.save()

    if action == "validate_content":
        now = timezone.now()
        sequence.sessions.update(
            is_validated=True,
            validated_by=user,
            validated_at=now,
        )
        SessionActivity.objects.filter(session__sequence=sequence).update(
            is_validated=True,
            validated_by=user,
            validated_at=now,
        )
    elif action == "invalidate_content":
        sequence.sessions.update(
            is_validated=False,
            validated_by=None,
            validated_at=None,
        )
        SessionActivity.objects.filter(session__sequence=sequence).update(
            is_validated=False,
            validated_by=None,
            validated_at=None,
        )

    # 4. Enregistrement de l'historique
    ReviewAction.objects.create(
        sequence=sequence, 
        user=user, 
        action_type=action.upper(), 
        comment=comment,
        reason=reason
    )

    return sequence