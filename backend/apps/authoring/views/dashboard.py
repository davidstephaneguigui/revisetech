from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.accounts.decorators import get_user_roles, is_designer
from apps.pedagogy.models import Chapter, Sequence

from ..forms import SequenceForm
from ..models import ActivityProposal


@login_required
@is_designer
def designer_dashboard(request):
    open_status = request.GET.get('status', '')
    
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
        "INTENTIONS": ("DRAFT", "PENDING"),
        "IN_PROGRESS": ("VALIDATED", "CONTENT_PENDING"),
        "VALIDATED": ("CONTENT_VALIDATED",),
        "PUBLISHED": ("PUBLISHED",),
    }
    selected_statuses = status_filters.get(open_status)
    if selected_statuses:
        sequences = sequences.filter(status__in=selected_statuses)

    chapter_tabs = []
    for chapter in chapters:
        chapter_sequences = list(sequences.filter(chapter=chapter))
        if open_status and not chapter_sequences:
            continue

        if is_regulator:
            sections = [
                {
                    "key": "all",
                    "title": "Toutes les séquences",
                    "sequences": chapter_sequences,
                },
            ]
        else:
            sections = [
                {
                    "key": "mine",
                    "title": "Mes séquences",
                    "sequences": [
                        seq for seq in chapter_sequences
                        if seq.creator_id == request.user.pk
                    ],
                },
                {
                    "key": "others",
                    "title": "Séquences des autres concepteurs",
                    "sequences": [
                        seq for seq in chapter_sequences
                        if seq.creator_id != request.user.pk
                    ],
                },
            ]

        chapter_tabs.append({"chapter": chapter, "sections": sections})

    # Construction du fil d'Ariane dynamique selon le statut
    status_labels = {
        'INTENTIONS': 'Intentions',
        'IN_PROGRESS': 'En cours',
        'VALIDATED': 'Validées',
        'PUBLISHED': 'Publiées',
    }
    
    current_status_label = status_labels.get(open_status, 'Mon Atelier')
    
    breadcrumbs = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
    ]

    if len(chapter_tabs) == 1:
        breadcrumbs.extend([
            {"label": "Mon Atelier", "url": reverse("designer_dashboard")},
            {"label": chapter_tabs[0]["chapter"].name, "url": None},
        ])
    elif open_status:
        breadcrumbs.extend([
            {"label": "Mon Atelier", "url": reverse("designer_dashboard")},
            {"label": current_status_label, "url": None},
        ])
    else:
        breadcrumbs.append({"label": "Mon Atelier", "url": None})

    context = {
        'chapter_tabs': chapter_tabs,
        'is_regulator': is_regulator,
        'form': form,
        'chapters': Chapter.objects.all(),
        'pending_proposals_count': ActivityProposal.objects.filter(status='PENDING').count(),
        'open_status': open_status,
        'breadcrumbs': breadcrumbs,
    }
    
    return render(request, 'authoring/designer_home.html', context)

