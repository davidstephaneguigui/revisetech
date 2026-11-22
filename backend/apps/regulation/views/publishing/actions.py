from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.decorators import is_regulator
from apps.pedagogy.models import Sequence
from apps.regulation import workflow


@require_POST
@login_required
@is_regulator
@transaction.atomic
def publish_sequence(request, sequence_id):
    """Publish a validated sequence and update its chapter when complete."""
    sequence = get_object_or_404(
        Sequence.objects.select_for_update(),
        pk=sequence_id,
    )

    if sequence.status == "CONTENT_VALIDATED":
        workflow.apply(sequence, "publish", request.user)

        chapter = sequence.chapter
        if not chapter.sequences.exclude(status="PUBLISHED").exists():
            chapter.status = "PUBLISHED"
            chapter.save(update_fields=["status"])
            messages.success(request, f"La séquence « {sequence.name} » et son chapitre ont été publiés.")
        else:
            messages.success(request, f"La séquence « {sequence.name} » a été publiée. Le chapitre attend encore d’autres séquences.")

    return redirect(reverse("regulator_publishing_dashboard") + "?section=to_publish")


@require_POST
@login_required
@is_regulator
def request_second_review(request, sequence_id):
    """
    Allows a regulator to request a second review from another regulator.
    The status remains CONTENT_VALIDATED but the flag is raised.
    """
    sequence = get_object_or_404(Sequence, id=sequence_id)
    
    if sequence.status == 'CONTENT_VALIDATED':
        sequence.needs_second_review = True
        sequence.save()
        messages.success(request, f"Une seconde validation a été demandée pour la séquence '{sequence.name}'.")
            
    return redirect(reverse('regulator_publishing_dashboard') + '?section=second_reviews')


@require_POST
@login_required
@is_regulator
def unpublish_sequence(request, sequence_id):
    sequence = get_object_or_404(Sequence, id=sequence_id)
    
    # 1. La séquence retourne dans la file d'attente de publication
    sequence.status = 'CONTENT_VALIDATED'
    sequence.save()
    
    # 2. Cascade sur les séances et activités
    for session in sequence.sessions.all():
        session.status = 'DRAFT'
        session.save()
        for activity in session.activities.all():
            activity.status = 'DRAFT'
            activity.save()
            
    messages.warning(request, f"La séquence '{sequence.name}' a été dépubliée.")
    return redirect(reverse('regulator_publishing_dashboard') + '?section=published')

