from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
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
def request_second_review(request, sequence_id):
    """Request another regulator's opinion on a submitted sequence.

    The sequence remains SUBMITTED: the request counts as half-validation, and a favourable opinion from the other regulator counts as final validation.
    """
    sequence = get_object_or_404(
        Sequence.objects.select_for_update(),
        pk=sequence_id,
    )

    try:
        workflow.apply(sequence, "request_second_review", request.user)
        sequence.first_regulator = request.user
        sequence.needs_second_review = True
        sequence.save(update_fields=["first_regulator", "needs_second_review"])
        messages.success(
            request,
            f"Un second avis a été demandé pour la séquence « {sequence.name} ».",
        )
    except (ValueError, PermissionDenied) as exc:
        messages.error(request, str(exc))

    return redirect(reverse("regulator_publishing_dashboard") + "?section=second_reviews")
