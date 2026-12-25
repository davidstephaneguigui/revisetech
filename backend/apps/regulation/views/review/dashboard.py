from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from apps.accounts.decorators import is_regulator
from apps.core.views.views import apprenticeship_stats
from apps.pedagogy.models import Chapter, Sequence


@login_required
@is_regulator
def regulator_to_validate(request):
    """List submitted sequences by chapter, with second review requests."""
    chapter_tabs = []

    for chapter in Chapter.objects.all().order_by("name"):
        sequences = Sequence.objects.filter(chapter=chapter)
        pending_contents = list(
            sequences.filter(status="SUBMITTED", needs_second_review=False)
            .annotate(
                session_count=Count("sessions", distinct=True),
                activity_count=Count("sessions__activities", distinct=True),
            )
            .order_by("created_at", "pk")
        )
        second_reviews = list(
            sequences.filter(status="SUBMITTED", needs_second_review=True)
            .annotate(
                session_count=Count("sessions", distinct=True),
                activity_count=Count("sessions__activities", distinct=True),
            )
            .order_by("created_at", "pk")
        )
        all_sequences = list(sequences.order_by("name", "pk"))

        if pending_contents or second_reviews:
            chapter_tabs.append(
                {
                    "chapter": chapter,
                    "pending_contents": pending_contents,
                    "second_reviews": second_reviews,
                    "all_sequences": all_sequences,
                    "total_actions": len(pending_contents) + len(second_reviews),
                }
            )

    chapter_tabs.sort(key=lambda item: item["total_actions"], reverse=True)

    context = {
        "role": "Régulateur",
        "chapter_tabs": chapter_tabs,
        "breadcrumbs": [
            {"label": "Accueil", "url": reverse("regulator_space_home")},
            {"label": "À valider", "url": None},
        ],
    }
    return render(request, "review/regulator_to_validate.html", context)


@login_required
@is_regulator
def regulator_validated(request):
    """List validated sequences by chapter for the regulator."""
    chapter_tabs = []

    for chapter in Chapter.objects.all().order_by("name"):
        published = list(
            Sequence.objects.filter(chapter=chapter, status="VALIDATED")
            .select_related("creator")
            .annotate(prescription_count=Count("classes", distinct=True))
            .order_by("-id")
        )
        if published:
            chapter_tabs.append(
                {
                    "chapter": chapter,
                    "published": published,
                }
            )

    context = {
        "role": "Régulateur",
        "chapter_tabs": chapter_tabs,
        "breadcrumbs": [
            {"label": "Accueil", "url": reverse("regulator_space_home")},
            {"label": "Séquences validées", "url": None},
        ],
    }
    return render(request, "review/regulator_validated.html", context)


@login_required
@is_regulator
def regulator_results(request):
    """Show the learning statistics from the regulator space."""
    return apprenticeship_stats(request)


@login_required
@is_regulator
def regulator_chapter_detail(request, chapter_id):
    """List every sequence of one chapter for the regulator."""
    chapter = get_object_or_404(Chapter, id=chapter_id)
    sequences = Sequence.objects.filter(chapter=chapter).order_by("name", "pk")

    context = {
        "role": "Régulateur",
        "chapter": chapter,
        "sequences": sequences,
        "breadcrumbs": [
            {"label": "Accueil", "url": reverse("regulator_space_home")},
            {"label": chapter.name, "url": None},
        ],
    }
    return render(request, "review/regulator_chapter_detail.html", context)
