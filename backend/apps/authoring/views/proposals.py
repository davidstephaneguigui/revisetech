from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.decorators import is_designer, is_teacher
from apps.classroom.models import ActivitySelection
from apps.learning.catalogue import catalogue_all_activities
from apps.pedagogy.models import Activity

from ..models import ActivityProposal


@login_required
@is_designer
def designer_proposals(request):
    proposals = ActivityProposal.objects.filter(status='PENDING').order_by('-created_at')
    return render(request, 'authoring/designer_proposals.html', {'proposals': proposals})


@require_POST
@login_required
@is_teacher
def propose_activity(request, activity_id):
    activity = get_object_or_404(Activity, id=activity_id, is_local=True)
    if activity.creator == request.user:
        if not ActivityProposal.objects.filter(activity=activity, status='PENDING').exists():
            ActivityProposal.objects.create(activity=activity, teacher=request.user)
            messages.success(request, "Votre activité a été proposée au concepteur.")
        else:
            messages.warning(request, "Cette activité est déjà en attente de validation.")
    return redirect(request.META.get('HTTP_REFERER', 'dashboard_home'))


@transaction.atomic
@require_POST
@login_required
@is_designer
def handle_proposal(request, proposal_id, action):
    proposal = get_object_or_404(ActivityProposal, id=proposal_id)
    
    if action == 'accept':
        activity = proposal.activity
        classe = activity.classe

        # 1. L'activité rejoint le référentiel global
        activity.is_local = False
        activity.classe = None
        activity.save(update_fields=['is_local', 'classe'])

        # 2. La classe qui l'utilisait la garde : la sélection remplace
        #    l'appartenance locale qu'on vient d'effacer.
        if classe is not None:
            ActivitySelection.objects.get_or_create(
                classe=classe,
                activity=activity,
                defaults={'is_used': True},
            )

        # 3. On valide la proposition
        proposal.status = 'ACCEPTED'
        proposal.save()
        
        messages.success(request, f"L'activité '{activity.title}' a été promue au rang de référentiel global.")
        
    elif action == 'reject':
        proposal.status = 'REJECTED'
        proposal.save()
        
        messages.warning(request, "La proposition a été refusée.")
        
    return redirect('designer_proposals')


def _activity_bank_context(request, bank_mode):
    """Build the shared grid context for designers and teachers."""
    validated_ids = catalogue_all_activities().values("pk")
    accepted_ids = ActivityProposal.objects.filter(status="ACCEPTED").values(
        "activity_id"
    )
    activities = list(
        Activity.objects.filter(
            Q(pk__in=validated_ids) | Q(pk__in=accepted_ids),
            is_local=False,
        )
        .annotate(reuse_count=Count("clones", distinct=True))
        .order_by("title", "pk")
    )
    regular = [activity for activity in activities if not activity.is_challenge]
    challenges = [activity for activity in activities if activity.is_challenge]
    tabs = [
        {"key": "all", "label": "Toutes", "activities": activities},
        {
            "key": "course",
            "label": "Cours",
            "activities": [
                activity for activity in regular
                if activity.activity_type == "COURSE"
            ],
        },
        {
            "key": "tp",
            "label": "TP",
            "activities": [
                activity for activity in regular
                if activity.activity_type == "TP"
            ],
        },
        {
            "key": "exercices",
            "label": "Exercices",
            "activities": [
                activity for activity in regular
                if activity.activity_type == "EXERCISE"
            ],
        },
        {
            "key": "quiz",
            "label": "Quiz",
            "activities": [
                activity for activity in regular
                if activity.activity_type == "QUIZ"
            ],
        },
        {
            "key": "evaluations",
            "label": "Évaluations",
            "activities": [
                activity for activity in regular
                if activity.activity_type == "EVALUATION"
            ],
        },
        {
            "key": "defis",
            "label": "Défis",
            "activities": challenges,
        },
    ]

    context = {
        "bank_mode": bank_mode,
        "tabs": tabs,
        "activities_count": len(activities),
        "breadcrumbs": [
            {"label": "Accueil", "url": reverse("dashboard_home")},
            {"label": "Banque des activités", "url": None},
        ],
    }
    if bank_mode == "teacher":
        context["classes"] = request.user.main_classes.order_by("name", "id")
    return context


@login_required
@is_designer
def activity_bank(request):
    """Display the shared bank in designer mode."""
    return render(
        request,
        "authoring/activity_bank.html",
        _activity_bank_context(request, "designer"),
    )


@login_required
@is_teacher
def teacher_activity_bank(request):
    """Display the shared bank in teacher mode."""
    return render(
        request,
        "authoring/activity_bank.html",
        _activity_bank_context(request, "teacher"),
    )
