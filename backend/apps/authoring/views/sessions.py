from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from ai_services.services import GenerationError
from apps.accounts.decorators import is_designer
from apps.pedagogy.models import Sequence, Session, SessionActivity
from apps.pedagogy.services import (
    flag_activity_sequences_for_review,
    is_sequence_read_only,
)

from ..forms import (
    ActivityForm,
    ActivityGenerationForm,
    ActivityImportForm,
    SessionDetailGenerationForm,
    SessionDetailImportForm,
    SessionForm,
)
from ..generation import generate_document
from ..importing import import_activity_plan, import_session_detail
from ..prompts import prompt_text


@login_required
@is_designer
def session_detail_construction_guide(request, session_id):
    """Import an ordered outline and its draft activities into a session."""
    editable_sequences = Sequence.objects.filter(
        creator=request.user,
        status__in=["DRAFT"],
    )
    session = get_object_or_404(
        Session,
        pk=session_id,
        sequence__in=editable_sequences,
    )

    schema_path = (
        Path(__file__).resolve().parents[1]
        / "schemas"
        / "session-detail.schema.json"
    )

    if request.method == "GET" and request.GET.get("download") == "schema":
        return FileResponse(
            schema_path.open("rb"),
            as_attachment=True,
            filename=schema_path.name,
            content_type="application/json",
        )

    form = SessionDetailImportForm(
        request.POST if request.method == "POST" else None
    )

    if request.method == "POST" and form.is_valid():
        import_session_detail(
            request.user, session, form.cleaned_data["session_detail_json"]
        )

        messages.success(request, "Le déroulé a été ajouté à la séance.")
        return redirect("manage_session", session_id=session.pk)

    return render(
        request,
        "authoring/construction_guide.html",
        {
            "page_title": "Schéma et prompt du déroulé de séance",
            "import_form": form,
            "import_button": "Ajouter au déroulé",
            "schema_filename": schema_path.name,
            "import_back_url": reverse("manage_session", args=[session.pk]),
            "import_back_label": "Retour à la séance",
            "import_prompt": prompt_text(
                "session_detail",
                name=session.name,
                objective=session.objective or "à déduire du support",
            ),
            "simple_url": reverse("session_generation", args=[session.pk]),
            "simple_label": "Génération directe",            
        },
    )


@login_required
@is_designer
def session_generation(request, session_id):
    """Generate a session outline from one editable document."""
    editable_sessions = Session.objects.filter(
        sequence__creator=request.user,
        sequence__status="DRAFT",
    ).select_related("sequence__chapter")
    session = get_object_or_404(editable_sessions, pk=session_id)

    if request.method == "POST":
        form = SessionDetailGenerationForm(request.POST, request.FILES)
        if form.is_valid():
            sequence = session.sequence
            context = (
                f"Séquence : {sequence.name}\n"
                f"Objectifs de la séquence : "
                f"{sequence.objectives or 'non renseignés'}\n"
                f"Séance : {session.name}\n"
                f"Objectif de la séance : "
                f"{session.objective or 'à déduire du support'}"
            )
            try:
                data = generate_document(
                    "session_detail",
                    form.cleaned_data["document"],
                    context=context,
                    name=session.name,
                    objective=session.objective or "à déduire du support",
                )
            except GenerationError as error:
                form.add_error(None, str(error))
            else:
                import_session_detail(request.user, session, data)
                messages.success(
                    request,
                    "Le déroulé a été généré en brouillon. "
                    "Relisez-le avant de le soumettre.",
                )
                return redirect(
                    "manage_session",
                    sequence_id=sequence.pk,
                    session_id=session.pk,
                )
    else:
        form = SessionDetailGenerationForm()

    sequence = session.sequence
    chapter = sequence.chapter

    breadcrumbs = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
        {"label": "Atelier de conception", "url": reverse("designer_dashboard")},
        {
            "label": chapter.name,
            "url": reverse("designer_chapter_detail", args=[chapter.pk]),
        },
        {
            "label": sequence.name,
            "url": reverse("manage_sequence", args=[sequence.pk]),
        },
        {
            "label": session.name,
            "url": reverse(
                "manage_session",
                args=[session.sequence_id, session.pk],
            ),
        },
        {"label": "Générer une séance", "url": None},
    ]

    return render(
        request,
        "authoring/generation_form.html",
        {
            "page_title": "Générer une séance",
            "page_lead": (
                "Une séance à préparer ? Déposez le document qui la décrit : "
                "l’IA propose son déroulé — les temps de travail, les consignes "
                "et les activités — en s’appuyant sur la séquence et la séance "
                "ouvertes. Tout arrive en brouillon : relisez, corrigez et "
                "complétez à votre rythme."
            ),
            "form": form,
            "submit_label": "Générer le déroulé",
            "back_url": reverse(
                "manage_session",
                args=[session.sequence_id, session.pk],
            ),
            "back_label": "Retour à la séance",
            "advanced_url": reverse(
                "session_detail_construction_guide",
                args=[session.pk],
            ),
            "advanced_label": "Méthode avancée : prompt et schéma",
            "breadcrumbs": breadcrumbs,
        },
    )


@login_required
@is_designer
def activity_generation(request, session_id):
    """Generate a draft activity for one session from an editable document."""
    session = get_object_or_404(
        Session.objects.select_related("sequence__chapter"),
        pk=session_id,
        sequence__creator=request.user,
        sequence__status="DRAFT",
    )
    sequence = session.sequence

    if request.method == "POST":
        form = ActivityGenerationForm(request.POST, request.FILES)
        if form.is_valid():
            context = (
                f"Séquence : {sequence.name}\n"
                f"Objectifs de la séquence : "
                f"{sequence.objectives or 'non renseignés'}\n"
                f"Séance : {session.name}\n"
                f"Objectif de la séance : "
                f"{session.objective or 'non renseigné'}"
            )
            try:
                data = generate_document(
                    "activity",
                    form.cleaned_data["document"],
                    context=context,
                )
            except GenerationError as error:
                form.add_error(None, str(error))
            else:
                activity = import_activity_plan(request.user, session, data)
                if activity.activity_type == "QUIZ":
                    messages.success(
                        request,
                        "Le quiz a été généré en brouillon. "
                        "Relisez et retouchez ses questions.",
                    )
                    return redirect(
                        "manage_quiz_questions",
                        activity_id=activity.pk,
                    )
                messages.success(
                    request,
                    "L’activité a été générée en brouillon. "
                    "Relisez-la avant de la soumettre.",
                )
                return redirect("edit_activity", activity_id=activity.pk)
    else:
        form = ActivityGenerationForm()

    chapter = sequence.chapter
    breadcrumbs = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
        {"label": "Atelier de conception", "url": reverse("designer_dashboard")},
        {
            "label": chapter.name,
            "url": reverse("designer_chapter_detail", args=[chapter.pk]),
        },
        {
            "label": sequence.name,
            "url": reverse("manage_sequence", args=[sequence.pk]),
        },
        {
            "label": session.name,
            "url": reverse(
                "manage_session",
                args=[sequence.pk, session.pk],
            ),
        },
        {"label": "Générer une activité", "url": None},
    ]

    return render(
        request,
        "authoring/generation_form.html",
        {
            "page_title": "Générer une activité",
            "page_lead": (
                "Une activité à préparer pour cette séance ? Déposez le "
                "document qui la décrit : l’IA propose un titre, un type, "
                "le contenu ou les questions. L’activité est ajoutée en "
                "brouillon à la séance : relisez-la et corrigez-la à votre "
                "rythme."
            ),
            "form": form,
            "submit_label": "Générer l’activité",
            "back_url": reverse(
                "manage_session",
                args=[sequence.pk, session.pk],
            ),
            "back_label": "Retour à la séance",
            "advanced_url": reverse(
                "activity_construction_guide",
                args=[session.pk],
            ),
            "advanced_label": "Méthode avancée : prompt et schéma",
            "breadcrumbs": breadcrumbs,
        },
    )


@login_required
@is_designer
def activity_construction_guide(request, session_id):
    """Import a validated activity JSON into a draft session."""
    editable_sessions = Session.objects.filter(
        sequence__creator=request.user,
        sequence__status="DRAFT",
    ).select_related("sequence__chapter")
    session = get_object_or_404(editable_sessions, pk=session_id)
    sequence = session.sequence

    schema_path = (
        Path(__file__).resolve().parents[1]
        / "schemas"
        / "activity.schema.json"
    )

    if request.method == "GET" and request.GET.get("download") == "schema":
        return FileResponse(
            schema_path.open("rb"),
            as_attachment=True,
            filename=schema_path.name,
            content_type="application/json",
        )

    form = ActivityImportForm(request.POST if request.method == "POST" else None)

    if request.method == "POST" and form.is_valid():
        activity = import_activity_plan(
            request.user,
            session,
            form.cleaned_data["activity_json"],
        )
        messages.success(request, "L’activité a été ajoutée à la séance.")
        return redirect("edit_activity", activity_id=activity.pk)

    return render(
        request,
        "authoring/construction_guide.html",
        {
            "page_title": "Schéma et prompt de l’activité",
            "import_form": form,
            "import_button": "Ajouter l’activité",
            "schema_filename": schema_path.name,
            "import_back_url": reverse(
                "manage_session",
                args=[sequence.pk, session.pk],
            ),
            "import_back_label": "Retour à la séance",
            "import_prompt": prompt_text("activity"),
            "simple_url": reverse(
                "activity_generation",
                args=[session.pk],
            ),
            "simple_label": "Génération directe",
        },
    )


@login_required
@is_designer
def manage_session(request, session_id, sequence_id=None):
    """Display a session and redirect legacy links to its canonical URL."""
    sessions = Session.objects.filter(sequence__creator=request.user)
    if sequence_id is not None:
        sessions = sessions.filter(sequence_id=sequence_id)

    session = get_object_or_404(sessions, pk=session_id)

    if sequence_id is None and request.method in ("GET", "HEAD"):
        return redirect(
            "manage_session",
            sequence_id=session.sequence_id,
            session_id=session.pk,
        )

    links = list(
        SessionActivity.objects.filter(session=session)
        .select_related("activity")
        .order_by("order", "pk")
    )
    for link in links:
        link.activity.session_link = link
    activities = [link.activity for link in links]

    read_only = is_sequence_read_only(session.sequence)

    if request.method == "POST" and read_only:
        messages.error(
            request,
            "Cette séance appartient à une séquence validée ou archivée : "
            "elle est en lecture seule.",
        )
        return redirect(
            "manage_session",
            sequence_id=session.sequence_id,
            session_id=session.pk,
        )
    
    if request.method == 'POST':
        form = ActivityForm(request.POST, request.FILES)
        if form.is_valid():
            activity = form.save(commit=False)
            activity.creator = request.user
            activity.save()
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
            messages.success(request, "L'activité a été créée avec succès.")
            return redirect(
                "manage_session",
                sequence_id=session.sequence_id,
                session_id=session.pk,
            )
    else:
        form = ActivityForm()

    sequence = session.sequence
    chapter = sequence.chapter

    breadcrumbs = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
        {"label": "Mon Atelier", "url": reverse("designer_dashboard")},
        {
            "label": chapter.name,
            "url": reverse("designer_chapter_detail", args=[chapter.pk]),
        },
        {
            "label": sequence.name,
            "url": reverse("manage_sequence", args=[sequence.pk]),
        },
        {"label": session.name, "url": None},
    ]

    
    context = {
        'session': session,
        'activities': activities,
        'form': form,
        'read_only' : read_only,
        'breadcrumbs' : breadcrumbs,
    }
    
    return render(request, 'authoring/manage_session.html', context)


@login_required
@is_designer
def edit_session(request, session_id):
    """
    Display and handle the editing of an existing session.
    """
    session = get_object_or_404(Session, id=session_id, sequence__creator=request.user)

    if session.sequence.status != "DRAFT":
        messages.error(
            request,
            "Une séance peut être modifiée uniquement lorsque la séquence est en cours.",
        )
        return redirect("manage_session", session_id=session.pk)
    
    if request.method == 'POST':
        form = SessionForm(request.POST, instance=session)
        if form.is_valid():
            form.save()
            messages.success(request, "La séance a été modifiée avec succès.")
            return redirect('manage_sequence', sequence_id=session.sequence.id)
    else:
        form = SessionForm(instance=session)

    breadcrumbs = [
            {'label': 'Mon Atelier', 'url': reverse('designer_dashboard')},
            {'label': session.sequence.chapter.name, 'url': reverse('designer_chapter_detail', args=[session.sequence.chapter.id])},
            {'label': session.sequence.name, 'url': reverse('manage_sequence', args=[session.sequence.id])},
            {'label': f'Éditer : {session.name}', 'url': None}
    ]
    
    context = {
        'session': session,
        'form': form,
        'breadcrumbs': breadcrumbs
    }
    
    return render(request, 'authoring/edit_session.html', context)


@require_POST
@login_required
@is_designer
def detach_activity_from_session(request, session_id, activity_id):
    """Remove one activity from a draft session without deleting it."""
    session = get_object_or_404(
        Session,
        pk=session_id,
        sequence__creator=request.user,
    )
    if is_sequence_read_only(session.sequence):
        messages.error(
            request,
            "Cette séance appartient à une séquence validée ou archivée : "
            "elle est en lecture seule.",
        )
        return redirect(
            "manage_session",
            sequence_id=session.sequence_id,
            session_id=session.pk,
        )

    link = get_object_or_404(
        SessionActivity,
        session=session,
        activity_id=activity_id,
    )
    if not link.is_deletable:
        messages.error(
            request,
            "Cette activité ne peut pas être retirée de la séance.",
        )
    else:
        link.delete()
        session.sequence.has_unreviewed_changes = True
        session.sequence.save(update_fields=["has_unreviewed_changes"])
        messages.success(request, "L'activité a été retirée de la séance.")
    return redirect(
        "manage_session",
        sequence_id=session.sequence_id,
        session_id=session.pk,
    )


@require_POST
@login_required
@is_designer
def move_session(request, session_id, direction):
    """
    Moves a session up or down by swapping its order with its neighbor.
    """
    from django.db import transaction
    
    session = get_object_or_404(Session, id=session_id, sequence__creator=request.user)

    if session.sequence.status != "DRAFT":
        messages.error(
            request,
            "Les séances peuvent être déplacées ou supprimées uniquement lorsque la séquence est en cours.",
        )
        return redirect("manage_sequence", sequence_id=session.sequence_id)
    
    if direction == 'up':
        neighbor = Session.objects.filter(sequence=session.sequence, order__lt=session.order).order_by('-order').first()
    else:
        neighbor = Session.objects.filter(sequence=session.sequence, order__gt=session.order).order_by('order').first()
    
    if neighbor:
        with transaction.atomic():
            # On sauvegarde les ordres actuels
            current_order = session.order
            neighbor_order = neighbor.order
            
            # 1. Move the session to a temporary negative order (free)
            session.order = -1
            session.save()
            
            # 2. Move the neighbour into the session's place
            neighbor.order = current_order
            neighbor.save()
            
            # 3. Move the session into the neighbour's place
            session.order = neighbor_order
            session.save()
        
    return redirect('manage_sequence', sequence_id=session.sequence.id)


@require_POST
@login_required
@is_designer
def delete_session(request, session_id):
    """
    Deletes a session and renumbers the remaining sessions to avoid gaps.
    """
    session = get_object_or_404(Session, id=session_id, sequence__creator=request.user)

    if session.sequence.status != "DRAFT":
        messages.error(
            request,
            "Les séances peuvent être déplacées ou supprimées uniquement lorsque la séquence est en cours.",
        )
        return redirect("manage_sequence", sequence_id=session.sequence_id)

    sequence = session.sequence
    
    if not session.is_validated:
        session.delete()
        
        # Renumber the remaining sessions
        remaining_sessions = sequence.sessions.order_by('order')
        for index, sess in enumerate(remaining_sessions, start=1):
            if sess.order != index:
                sess.order = index
                sess.save()
                
        messages.success(request, "La séance a été supprimée et les numéros ont été mis à jour.")
    else:
        messages.error(request, "Vous ne pouvez pas supprimer une séance qui a déjà été validée.")
        
    return redirect('manage_sequence', sequence_id=sequence.id)

