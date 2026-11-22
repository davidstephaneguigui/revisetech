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
def validate_sequence(request, sequence_id):
    """Approve a sequence's intention while preserving its existing sessions."""
    sequence = get_object_or_404(Sequence, id=sequence_id)

    if sequence.status == "PENDING":
        comment = request.POST.get("regulator_comment", "")
        if comment:
            sequence.regulator_comment = comment

        sequence.status = "VALIDATED"
        sequence.needs_second_review = False
        sequence.save()

        messages.success(
            request,
            f"L’intention de la séquence « {sequence.name} » a été validée.",
        )

    return redirect(reverse("regulator_dashboard") + "?section=intentions")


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
    Allows a regulator to cancel a validation with a mandatory reason and comment.
    """
    sequence = get_object_or_404(Sequence, id=sequence_id)
    
    # On vérifie d'abord si le statut permet l'annulation
    if sequence.status not in ['VALIDATED', 'CONTENT_PENDING', 'CONTENT_VALIDATED']:
        messages.error(request, "Cette action n'est pas autorisée pour cette séquence.")
        return redirect('regulator_dashboard')

    form = DevalidationForm(request.POST)
    if form.is_valid():
        action = form.save(commit=False)
        action.sequence = sequence
        action.user = request.user
        
        # Case 1: Cancelling intention validation
        if sequence.status == 'VALIDATED':
            action.action_type = 'INVALIDATE_INTENT'
            sequence.status = 'DRAFT'
            
        # Case 2: Cancelling content validation
        elif sequence.status in ['CONTENT_PENDING', 'CONTENT_VALIDATED']:
            action.action_type = 'INVALIDATE_CONTENT'
            sequence.status = 'VALIDATED'
            
        action.save()
        sequence.save()
        messages.warning(request, f"La validation de la séquence '{sequence.name}' a été annulée.")
    else:
        messages.error(request, "Vous devez obligatoirement justifier cette annulation par un commentaire.")
            
    return redirect('regulator_dashboard')


@require_POST
@login_required
@is_regulator
@transaction.atomic
def validate_content(request, sequence_id):
    """
    Allows a regulator to validate the final content of a sequence with a comment.
    Handles both first validation and second reviews.
    """
    sequence = get_object_or_404(
        Sequence.objects.select_for_update(),
        pk=sequence_id,
    )
    comment = request.POST.get('regulator_comment', '')
    
    # Case 1: First validation of the content
    if sequence.status == 'CONTENT_PENDING':
        # --- SÉCURITÉ 3.3 : Interdire de valider sa propre séquence ---
        if sequence.creator == request.user:
            messages.error(request, "Vous ne pouvez pas valider votre propre séquence. Un autre régulateur doit intervenir.")
            return redirect(reverse('regulator_dashboard') + '?section=contents')

        if sequence.needs_second_review and sequence.first_regulator_id == request.user.pk:
            messages.error(request, "Un autre régulateur doit donner le second avis.")
            return redirect(reverse("regulator_dashboard") + "?section=contents")

        if "request_second_review" in request.POST:
            if sequence.needs_second_review:
                messages.info(request, "Un second avis est déjà demandé pour cette séquence.")
            else:
                sequence.first_regulator = request.user
                sequence.needs_second_review = True
                sequence.save(update_fields=["first_regulator", "needs_second_review"])
                messages.success(request, "Second avis demandé. La séquence reste soumise.")
            return redirect(reverse("regulator_dashboard") + "?section=contents")

        try:
            # --- HISTORIQUE 2.1 : On utilise le workflow centralisé ---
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
            
    # Case 2: Second review requested by a regulator
    elif sequence.status == 'CONTENT_VALIDATED' and sequence.needs_second_review:
        # <-- On vérifie que ce n'est pas le même régulateur
        if sequence.first_regulator == request.user:
            messages.error(request, "Vous ne pouvez pas donner un second avis sur une séquence que vous avez déjà validée. Un autre régulateur doit intervenir.")
            return redirect(reverse('regulator_dashboard') + '?section=contents')
            
        sequence.regulator_comment += f"\n\n--- Second avis ---\n{comment}"
        sequence.needs_second_review = False
        sequence.save()
        messages.success(request, f"Votre second avis sur la séquence '{sequence.name}' a été enregistré.")
            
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
        # Utilisation du workflow centralisé (gère la vérification du statut DRAFT -> CONTENT_PENDING)
        workflow.apply(sequence, "submit_content", request.user)
        messages.success(request, "Le contenu de la séquence a été soumis au régulateur pour validation.")
    except (ValueError, PermissionDenied) as e:
        messages.error(request, str(e))
        
    return redirect('manage_sequence', sequence_id=sequence.id)

