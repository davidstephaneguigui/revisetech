from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.accounts.decorators import get_user_roles, is_designer
from apps.pedagogy.models import Chapter, Sequence

from ..forms import SequenceForm
from ..importing import PROMPT_SCHEMAS, schema_path
from ..models import ActivityProposal
from ..prompts import PROMPTS


def _work_progress(sequence):
    """Count the sessions that already hold at least one activity."""
    sessions = list(sequence.sessions.all())
    total = len(sessions)
    filled = 0
    current_session = None
    for session in sessions:
        if list(session.activities.all()):
            filled += 1
        elif current_session is None:
            current_session = session
    if total and filled == total:
        color = '#198754'
    elif filled and filled * 3 >= total:
        color = '#fd7e14'
    else:
        color = '#dc3545'
    return {
        'session_count': total,
        'filled_count': filled,
        'percent': round(100 * filled / total) if total else 0,
        'color': color,
        'current_session': current_session,
        'ready': bool(total) and filled == total,
    }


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

    chapters = Chapter.objects.select_related("matiere").order_by("name")
    is_regulator = "Régulateur" in get_user_roles(request.user)

    sequences = (
        Sequence.objects.select_related("creator", "chapter__matiere")
        .prefetch_related("sessions__activities")
        .order_by("name", "pk")
    )

    status_filters = {
        "INTENTIONS": ("DRAFT",),
        "IN_PROGRESS": ("SUBMITTED",),
        "VALIDATED": ("VALIDATED",),
        "PUBLISHED": ("VALIDATED",),
    }

    submitted_sequences = []

    if is_regulator:
        selected_statuses = status_filters.get(open_status)
        if selected_statuses:
            sequences = sequences.filter(status__in=selected_statuses)
        sequence_sections = [
            {"key": "all", "title": "Toutes les séquences", "chapters": []},
        ]
        show_all_chapters = True
        visible_chapters = chapters
    else:
        sequences = sequences.filter(
            creator=request.user,
            status__in=("DRAFT", "SUBMITTED"),
        )
        sequence_sections = [
            {"key": "mine", "title": "", "chapters": []},
        ]
        show_all_chapters = request.GET.get("chapters") == "all"
        if show_all_chapters:
            visible_chapters = chapters
        else:
            visible_chapters = chapters.filter(
                sequences__creator=request.user,
                sequences__status="DRAFT",
            ).distinct()

        submitted_sequences = list(
            sequences.filter(status="SUBMITTED").order_by("name", "pk")
        )
        for sequence in submitted_sequences:
            sequence.work_progress = _work_progress(sequence)

    for chapter in visible_chapters:
        chapter_sequences = list(sequences.filter(chapter_id=chapter.pk))

        if is_regulator and open_status and not chapter_sequences:
            continue

        for section in sequence_sections:
            if section["key"] == "all":
                visible_sequences = chapter_sequences
            else:
                visible_sequences = [
                    sequence for sequence in chapter_sequences
                    if sequence.creator_id == request.user.pk
                    and sequence.status == "DRAFT"
                ]

            if visible_sequences:
                for sequence in visible_sequences:
                    sequence.work_progress = _work_progress(sequence)
                section["chapters"].append({
                    "chapter": chapter,
                    "sequences": visible_sequences,
                })

    for section in sequence_sections:
        section["total_sequences"] = sum(
            len(group["sequences"]) for group in section["chapters"]
        )

    breadcrumbs = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
        {"label": "Atelier de conception", "url": None},
    ]

    context = {
        "sequence_sections": sequence_sections,
        "submitted_sequences": submitted_sequences,
        "show_all_chapters": show_all_chapters,
        "is_regulator": is_regulator,
        "form": form,
        "chapters": Chapter.objects.all(),
        "pending_proposals_count": ActivityProposal.objects.filter(
            status="PENDING"
        ).count(),
        "open_status": open_status,
        "breadcrumbs": breadcrumbs,
    }

    return render(request, 'authoring/designer_home.html', context)


@login_required
@is_designer
def designer_validated(request):
    """List validated sequences by chapter, mine first, then the others."""
    sequences = list(
        Sequence.objects.filter(status="VALIDATED")
        .select_related("chapter__matiere", "creator")
        .prefetch_related("sessions__activities")
        .order_by("name", "pk")
    )

    for sequence in sequences:
        sequence.work_progress = _work_progress(sequence)

    chapters = []
    for chapter in Chapter.objects.select_related("matiere").order_by("name"):
        chapter_sequences = [
            sequence for sequence in sequences
            if sequence.chapter_id == chapter.pk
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
        {"label": "Séquences validées", "url": None},
    ]
    return render(
        request,
        "authoring/designer_validated.html",
        {"chapters": chapters, "breadcrumbs": breadcrumbs},
    )


@login_required
@is_designer
def designer_other_sequences(request):
    """List other designers' submitted or in-progress sequences."""
    sequences = list(
        Sequence.objects.filter(status__in=("SUBMITTED", "DRAFT"))
        .exclude(creator=request.user)
        .select_related("chapter__matiere", "creator")
        .prefetch_related("sessions__activities")
        .order_by("name", "pk")
    )

    for sequence in sequences:
        sequence.work_progress = _work_progress(sequence)

    chapters = []
    for chapter in Chapter.objects.select_related("matiere").order_by("name"):
        chapter_sequences = [
            sequence for sequence in sequences
            if sequence.chapter_id == chapter.pk
        ]
        if chapter_sequences:
            chapters.append({
                "chapter": chapter,
                "sequences": chapter_sequences,
            })

    breadcrumbs = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
        {"label": "Séquences des autres concepteurs", "url": None},
    ]
    return render(
        request,
        "authoring/designer_other_sequences.html",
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


@login_required
@is_designer
def prompt_schema(request, kind):
    """Download the JSON schema attached to one prompt."""
    if kind not in PROMPT_SCHEMAS:
        raise Http404
    schema_kind = "sequence_full" if kind == "sequence" else kind
    path = schema_path(schema_kind)
    return FileResponse(
        path.open("rb"),
        as_attachment=True,
        filename=path.name,
        content_type="application/json",
    )