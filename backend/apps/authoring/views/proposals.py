from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.accounts.decorators import is_designer, is_teacher
from apps.classroom.models import ActivitySelection
from apps.classroom.utils import get_assignable_sequences
from apps.learning.catalogue import catalogue_all_activities
from apps.pedagogy.models import Activity, Session, SessionActivity
from apps.pedagogy.services import (
    READ_ONLY_SEQUENCE_STATUSES,
    activity_is_read_only,
    clone_activity,
    flag_activity_sequences_for_review,
)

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
    referer = request.META.get("HTTP_REFERER", "")
    if referer and url_has_allowed_host_and_scheme(
        referer,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(referer)
    return redirect("dashboard_home")


@transaction.atomic
@require_POST
@login_required
@is_designer
def handle_proposal(request, proposal_id, action):
    proposal = get_object_or_404(
        ActivityProposal,
        id=proposal_id,
        status="PENDING",
    )
    
    if action == 'accept':
        activity = proposal.activity
        classe = activity.classe

        # 1. The activity joins the global catalogue
        activity.is_local = False
        activity.classe = None
        activity.save(update_fields=['is_local', 'classe'])

        # 2. The class using it keeps it: the selection replaces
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


def _bank_activities():
    """Return global validated or accepted activities with reuse count."""
    validated_ids = catalogue_all_activities().values("pk")
    accepted_ids = ActivityProposal.objects.filter(status="ACCEPTED").values(
        "activity_id"
    )
    return (
        Activity.objects.filter(
            Q(pk__in=validated_ids) | Q(pk__in=accepted_ids),
            is_local=False,
        )
        .annotate(reuse_count=Count("clones", distinct=True))
        .order_by("title", "pk")
    )


def _editable_sessions(user):
    """Return sessions of the designer's non-frozen sequences."""
    return (
        Session.objects.filter(sequence__creator=user)
        .exclude(sequence__status__in=READ_ONLY_SEQUENCE_STATUSES)
        .select_related("sequence")
        .order_by("sequence__name", "sequence_id", "order", "pk")
    )


def _teacher_targets(user):
    """Return the teacher's classes with their preparable sessions."""
    assignable = get_assignable_sequences(user)
    targets = []
    for classe in user.main_classes.order_by("name", "id"):
        sessions = (
            Session.objects.filter(
                sequence__in=assignable,
                sequence__classes=classe,
            )
            .select_related("sequence")
            .order_by("sequence__name", "sequence_id", "order", "pk")
        )
        targets.append({"classe": classe, "sessions": sessions})
    return targets


def _owned_clones(user):
    """Return the designer's cloned activities, most recent first."""
    return list(
        Activity.objects.filter(
            creator=user,
            is_local=False,
            cloned_from__isnull=False,
        )
        .select_related("cloned_from")
        .order_by("-pk")
    )


def _activity_bank_context(request, bank_mode):
    """Build the shared grid context for designers and teachers."""
    activities = list(_bank_activities())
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
            "key": "tableaux",
            "label": "Tableaux blancs",
            "activities": [
                activity for activity in regular
                if activity.activity_type == "WHITEBOARD"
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
        "activities": activities,
        "activities_count": len(activities),
        "breadcrumbs": [
            {"label": "Accueil", "url": reverse("dashboard_home")},
            {"label": "Banque des activités", "url": None},
        ],
    }
    if bank_mode == "teacher":
        context["classes"] = request.user.main_classes.order_by("name", "id")
        context["teacher_targets"] = _teacher_targets(request.user)
    else:
        context["editable_sessions"] = _editable_sessions(request.user)
        clones = _owned_clones(request.user)
        context["clones"] = clones[:12]
        context["more_clones"] = clones[12:]
        context["clones_count"] = len(clones)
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


@require_POST
@login_required
@is_designer
def clone_bank_activity(request, activity_id):
    """Clone a bank activity and optionally attach it to a session."""
    activity = get_object_or_404(_bank_activities(), pk=activity_id)
    session = None
    session_id = request.POST.get("session_id")
    if session_id:
        try:
            session = _editable_sessions(request.user).get(pk=session_id)
        except (Session.DoesNotExist, ValueError):
            messages.error(request, "La séance choisie n'est pas disponible.")
            return redirect("activity_bank")

    clone = clone_activity(activity, creator=request.user)
    if session is not None:
        last_order = (
            session.session_activities.order_by("-order")
            .values_list("order", flat=True)
            .first()
            or 0
        )
        SessionActivity.objects.create(
            session=session,
            activity=clone,
            order=last_order + 1,
        )
        flag_activity_sequences_for_review(clone)
    messages.success(request, f"L'activité '{activity.title}' a été clonée.")
    return redirect("edit_activity", activity_id=clone.pk)


@require_POST
@login_required
@is_designer
def attach_activity_to_session(request, activity_id):
    """Attach an owned activity to one of the designer's editable sessions."""
    activity = get_object_or_404(Activity, pk=activity_id, creator=request.user)
    if activity_is_read_only(activity):
        messages.error(
            request,
            "Cette activité appartient à une séquence validée ou archivée : "
            "elle est en lecture seule.",
        )
        return redirect("edit_activity", activity_id=activity.pk)

    try:
        session = _editable_sessions(request.user).get(
            pk=request.POST.get("session_id")
        )
    except (Session.DoesNotExist, ValueError):
        messages.error(request, "Choisissez une séance disponible.")
        return redirect("edit_activity", activity_id=activity.pk)

    last_order = (
        session.session_activities.order_by("-order")
        .values_list("order", flat=True)
        .first()
        or 0
    )
    SessionActivity.objects.create(
        session=session,
        activity=activity,
        order=last_order + 1,
    )
    flag_activity_sequences_for_review(activity)
    messages.success(
        request,
        f"L'activité a été rattachée à la séance « {session.name} ».",
    )
    return redirect("edit_activity", activity_id=activity.pk)
