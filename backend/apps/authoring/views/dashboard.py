from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.accounts.decorators import get_user_roles, is_designer
from apps.classroom.models import Classe
from apps.learning.models import Result
from apps.pedagogy.models import Activity, Chapter, Sequence, Session

from ..forms import SequenceForm
from ..models import ActivityProposal
from ..prompts import PROMPTS


@login_required
@is_designer
def designer_dashboard(request):
    open_status = request.GET.get('status', '')
    
    if open_status == "INTENTIONS" and request.method in ("GET", "HEAD"):
        return redirect("designer_dashboard")

    if request.method == 'POST':
        form = SequenceForm(request.POST)
        form.fields['chapter'].queryset = Chapter.objects.all()
        if form.is_valid():
            sequence = form.save(commit=False)
            sequence.creator = request.user
            sequence.save()
            messages.success(request, "La séquence a été créée avec succès.")
            return redirect('designer_dashboard')
    else:
        form = SequenceForm()
        form.fields['chapter'].queryset = Chapter.objects.all()

    chapters = Chapter.objects.order_by("name")
    is_regulator = "Régulateur" in get_user_roles(request.user)

    sequences = Sequence.objects.select_related("creator").order_by("name", "pk")

    status_filters = {
        "INTENTIONS": ("EN_COURS",),
        "IN_PROGRESS": ("SOUMISE",),
        "VALIDATED": ("VALIDEE",),
        "PUBLISHED": ("VALIDEE",),
    }
    selected_statuses = status_filters.get(open_status)
    if selected_statuses:
        sequences = sequences.filter(status__in=selected_statuses)

    if is_regulator:
        sequence_sections = [
            {"key": "all", "title": "Toutes les séquences", "chapters": []},
        ]
    else:
        sequence_sections = [
            {"key": "mine", "title": "Mes séquences", "chapters": []},
            {
                "key": "others",
                "title": "Séquences des autres concepteurs",
                "chapters": [],
            },
        ]

    show_all_chapters = is_regulator or request.GET.get("chapters") == "all"
    visible_chapters = chapters

    if not show_all_chapters:
        visible_chapters = chapters.filter(
            sequences__creator=request.user,
        ).distinct()

    for chapter in visible_chapters:
        chapter_sequences = list(sequences.filter(chapter_id=chapter.pk))

        if open_status and not chapter_sequences:
            continue

        for section in sequence_sections:
            if section["key"] == "all":
                visible_sequences = chapter_sequences
            elif section["key"] == "mine":
                visible_sequences = [
                    sequence for sequence in chapter_sequences
                    if sequence.creator_id == request.user.pk
                ]
            else:
                visible_sequences = [
                    sequence for sequence in chapter_sequences
                    if sequence.creator_id != request.user.pk
                ]

            section["chapters"].append({
                "chapter": chapter,
                "sequences": visible_sequences,
            })

    breadcrumbs = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
        {"label": "Mon Atelier", "url": None},
    ]

    context = {
        "sequence_sections": sequence_sections,
        "show_all_chapters": show_all_chapters,        
        'is_regulator': is_regulator,
        'form': form,
        'chapters': Chapter.objects.all(),
        'pending_proposals_count': ActivityProposal.objects.filter(status='PENDING').count(),
        'open_status': open_status,
        'breadcrumbs': breadcrumbs,
    }
    
    return render(request, 'authoring/designer_home.html', context)


@login_required
@is_designer
def designer_sessions(request):
    sequences = (
        Sequence.objects.filter(creator=request.user, sessions__isnull=False)
        .prefetch_related("sessions")
        .distinct()
        .order_by("name", "pk")
    )
    breadcrumbs = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
        {"label": "Mon Atelier", "url": reverse("designer_dashboard")},
        {"label": "Séances", "url": None},
    ]
    return render(
        request,
        "authoring/designer_sessions.html",
        {"sequences": sequences, "breadcrumbs": breadcrumbs},
    )


@login_required
@is_designer
def designer_stats(request):
    sequences = Sequence.objects.filter(creator=request.user)
    sessions = Session.objects.filter(sequence__creator=request.user)
    activities = Activity.objects.filter(creator=request.user)
    results = Result.objects.filter(activity__creator=request.user)
    scores = [
        result.score / result.max_score * 20
        for result in results
        if result.max_score
    ]
    breadcrumbs = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
        {"label": "Mon Atelier", "url": reverse("designer_dashboard")},
        {"label": "Statistiques", "url": None},
    ]
    context = {
        "sequences_count": sequences.count(),
        "sessions_count": sessions.count(),
        "activities_count": activities.count(),
        "classes_count": Classe.objects.filter(
            sequences__creator=request.user
        ).distinct().count(),
        "results_count": results.count(),
        "average_score": round(sum(scores) / len(scores), 1) if scores else None,
        "breadcrumbs": breadcrumbs,
    }
    return render(request, "authoring/designer_stats.html", context)


@login_required
@is_designer
def prompt_library(request):
    """List the prompts the designer copies into an assistant."""
    breadcrumbs = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
        {"label": "Mon Atelier", "url": reverse("designer_dashboard")},
        {"label": "Bibliothèque de prompts", "url": None},
    ]
    return render(
        request,
        "authoring/prompt_library.html",
        {"prompts": PROMPTS, "breadcrumbs": breadcrumbs},
    )