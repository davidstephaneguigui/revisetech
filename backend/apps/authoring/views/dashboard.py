from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.accounts.decorators import get_user_roles, is_designer
from apps.pedagogy.models import Chapter, Sequence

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

    sequences = (
        Sequence.objects.select_related("creator")
        .prefetch_related("sessions")
        .order_by("name", "pk")
    )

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

            if visible_sequences:
                section["chapters"].append({
                    "chapter": chapter,
                    "sequences": visible_sequences,
                })

    breadcrumbs = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
        {"label": "Atelier de conception", "url": None},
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
def designer_validated(request):
    """List validated sequences by chapter, mine first, then the others."""
    sequences = (
        Sequence.objects.filter(status="VALIDEE")
        .select_related("chapter__matiere", "creator")
        .prefetch_related("sessions")
        .order_by("name", "pk")
    )
    chapters = []

    for chapter in Chapter.objects.order_by("name"):
        chapter_sequences = [
            sequence for sequence in sequences if sequence.chapter_id == chapter.pk
        ]
        if not chapter_sequences:
            continue
        chapters.append({
            "chapter": chapter,
            "mine": [
                sequence for sequence in chapter_sequences
                if sequence.creator_id == request.user.pk
            ],
            "others": [
                sequence for sequence in chapter_sequences
                if sequence.creator_id != request.user.pk
            ],
        })

    breadcrumbs = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
        {"label": "Atelier de conception", "url": reverse("designer_dashboard")},
        {"label": "Séquences validées", "url": None},
    ]
    return render(
        request,
        "authoring/designer_validated.html",
        {"chapters": chapters, "breadcrumbs": breadcrumbs},
    )


@login_required
@is_designer
def prompt_library(request):
    """List the prompts the designer copies into an assistant."""
    breadcrumbs = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
        {"label": "Atelier de conception", "url": reverse("designer_dashboard")},
        {"label": "Bibliothèque de prompts", "url": None},
    ]
    return render(
        request,
        "authoring/prompt_library.html",
        {"prompts": PROMPTS, "breadcrumbs": breadcrumbs},
    )