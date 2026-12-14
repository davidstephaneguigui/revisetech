from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.decorators import is_designer, is_regulator
from apps.pedagogy.models import Sequence
from apps.regulation import workflow
from apps.regulation.forms import DevalidationForm


@require_POST
@login_required
@is_regulator
def reject_sequence(request, sequence_id):
    """
    Allows a regulator to reject a sequence with a mandatory reason and comment.
    """
    sequence = get_object_or_404(Sequence, id=sequence_id)
    
    form = DevalidationForm(request.POST)
    if form.is_valid():
        # On récupère les données du formulaire sans le sauvegarder
        reason = form.cleaned_data.get('reason', 'OTHER')
        comment = form.cleaned_data.get('comment', '')
        
        try:
            # On utilise le workflow centralisé (qui gère le statut + l'historique)
            workflow.apply(sequence, "reject_content", request.user, comment, reason)
            messages.warning(request, f"La séquence '{sequence.name}' a été rejetée.")
        except (ValueError, PermissionDenied) as e:
            messages.error(request, str(e))
    else:
        messages.error(request, "Vous devez obligatoirement justifier votre rejet par un commentaire.")
    
    return redirect('regulator_dashboard')


@require_POST
@login_required
@is_regulator
def invalidate_sequence(request, sequence_id):
    """
    Sends a validated sequence back to work.

    Only ``VALIDEE`` can be invalidated: the four-state model has no validated
    intention left to cancel, and cancelling a submission is the designer's
    ``cancel_submission``, not a regulator action.
    """
    sequence = get_object_or_404(Sequence, id=sequence_id)

    if sequence.status != "VALIDEE":
        messages.error(request, "Cette action n'est pas autorisée pour cette séquence.")
        return redirect("regulator_dashboard")

    form = DevalidationForm(request.POST)
    if form.is_valid():
        reason = form.cleaned_data.get("reason", "OTHER")
        comment = form.cleaned_data.get("comment", "")
        try:
            workflow.apply(sequence, "invalidate_content", request.user, comment, reason)
            messages.warning(request, f"La validation de la séquence '{sequence.name}' a été annulée.")
        except (ValueError, PermissionDenied) as e:
            messages.error(request, str(e))
    else:
        messages.error(request, "Vous devez obligatoirement justifier cette annulation par un commentaire.")

    return redirect("regulator_dashboard")


@require_POST
@login_required
@is_regulator
@transaction.atomic
def validate_content(request, sequence_id):
    """Allow a regulator to validate the content of a submitted sequence."""
    sequence = get_object_or_404(
        Sequence.objects.select_for_update(),
        pk=sequence_id,
    )
    comment = request.POST.get('regulator_comment', '')

    if sequence.status != 'SOUMISE':
        return redirect(reverse('regulator_dashboard') + '?section=contents')

    try:
        request_comment = (sequence.regulator_comment or "").strip()
        workflow.apply(sequence, "validate_content", request.user, comment)

        if sequence.needs_second_review:
            second_comment = comment.strip()
            comments = []

            if request_comment:
                comments.append(f"Demande de second avis\n{request_comment}")
            if second_comment:
                comments.append(f"Second avis\n{second_comment}")

            sequence.regulator_comment = "\n\n".join(comments)
            sequence.needs_second_review = False
            sequence.save(update_fields=["regulator_comment", "needs_second_review"])
        else:
            sequence.first_regulator = request.user
            sequence.save(update_fields=["first_regulator"])

        messages.success(request, f"Le contenu de la séquence '{sequence.name}' a été validé.")
    except (ValueError, PermissionDenied) as e:
        messages.error(request, str(e))

    return redirect(reverse('regulator_dashboard') + '?section=contents')


@require_POST
@login_required
@is_designer
def submit_content(request, sequence_id):
    """
    Allows the designer to submit the filled sequence content to the regulator.
    """
    sequence = get_object_or_404(Sequence, id=sequence_id, creator=request.user)

    try:
        # Utilisation du workflow centralisé (gère la vérification du statut EN_COURS -> SOUMISE)
        workflow.apply(sequence, "submit_content", request.user)
        messages.success(request, "Le contenu de la séquence a été soumis au régulateur pour validation.")
    except (ValueError, PermissionDenied) as e:
        messages.error(request, str(e))
        
    return redirect('manage_sequence', sequence_id=sequence.id)

