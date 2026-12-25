from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from apps.accounts.decorators import is_regulator
from apps.pedagogy.models import Chapter, Sequence


@login_required
@is_regulator
def regulator_dashboard(request):
    """Show the regulator queues: to validate, second review and validated."""
    chapters = Chapter.objects.all().order_by("name")
    chapter_tabs = []

    for chapter in chapters:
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
            .order_by("created_at", "pk")
        )
        published = list(
            sequences.filter(status="VALIDATED")
            .annotate(prescription_count=Count("classes", distinct=True))
            .order_by("-id")
        )
        all_sequences = list(sequences.order_by("name", "pk"))

        if all_sequences:
            chapter_tabs.append(
                {
                    "chapter": chapter,
                    "pending_contents": pending_contents,
                    "second_reviews": second_reviews,
                    "published": published,
                    "all_sequences": all_sequences,
                    "total_actions": len(pending_contents) + len(second_reviews),
                }
            )

    chapter_tabs = sorted(
        chapter_tabs, key=lambda item: item["total_actions"], reverse=True
    )

    context = {
        "role": "Régulateur",
        "chapter_tabs": chapter_tabs,
        "breadcrumbs": [
            {"label": "Accueil", "url": reverse("dashboard_home")},
            {"label": "Espace Régulateur", "url": None},
        ],
    }
    return render(request, "review/regulator_home.html", context)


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
            {"label": "Accueil", "url": reverse("dashboard_home")},
            {"label": "Espace Régulateur", "url": reverse("regulator_dashboard")},
            {"label": chapter.name, "url": None},
        ],
    }
    return render(request, "review/regulator_chapter_detail.html", context)
