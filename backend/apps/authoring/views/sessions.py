from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.decorators import is_designer
from apps.pedagogy.models import Activity, Choice, Sequence, Session, SessionPhase
from apps.pedagogy.services import flag_activity_sequences_for_review

from ..forms import ActivityForm, SessionDetailImportForm, SessionForm


@login_required
@is_designer
def session_detail_construction_guide(request, session_id):
    """Import an ordered outline and its draft activities into a session."""
    editable_sequences = Sequence.objects.filter(
        creator=request.user,
        status__in=["EN_COURS"],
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
        phases = form.cleaned_data["session_detail_json"]["phases"]

        with transaction.atomic():
            sequence = get_object_or_404(
                editable_sequences.select_for_update(),
                pk=session.sequence_id,
            )
            session = get_object_or_404(
                Session.objects.select_for_update(),
                pk=session_id,
                sequence=sequence,
            )
            last_order = (
                session.phases.order_by("-order")
                .values_list("order", flat=True)
                .first()
            )

            for order, phase in enumerate(phases, start=(last_order or 0) + 1):
                activity = None
                activity_data = phase.get("activity")

                if activity_data:
                    activity = Activity.objects.create(
                        title=activity_data["title"].strip(),
                        activity_type=activity_data["type"],
                        content=activity_data.get("content", ""),
                        creator=request.user,
                    )
                    activity.sessions.add(session)

                    for question_order, question_data in enumerate(
                        activity_data.get("questions", []), start=1
                    ):
                        question = activity.questions.create(
                            text=question_data["text"],
                            order=question_order,
                        )
                        Choice.objects.bulk_create(
                            [
                                Choice(
                                    question=question,
                                    text=choice["text"],
                                    is_correct=choice["is_correct"],
                                )
                                for choice in question_data["choices"]
                            ]
                        )

                SessionPhase.objects.create(
                    session=session,
                    order=order,
                    name=phase["name"].strip(),
                    duration_minutes=phase.get("duration_minutes"),
                    objective=phase.get("objective", ""),
                    instructions=phase["instructions"],
                    activity=activity,
                )

            sequence.has_unreviewed_changes = True
            sequence.save(update_fields=["has_unreviewed_changes"])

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
            "import_prompt": (
                f"Prépare le déroulé de la séance « {session.name} » à partir "
                f"du support joint. Objectif : {session.objective or 'à déduire du support'}.\n"
                "Dans phases, décris les temps de travail dans l’ordre. "
                "Pour chacun, indique ce que font l’enseignant et les élèves. "
                "Ajoute une durée indicative si elle est raisonnablement estimable.\n"
                "Lorsqu’une activité est utile dans Revisetech, rédige son texte, "
                "son énoncé, son protocole ou ses questions de quiz. "
                "Pour une mise en commun orale, les consignes dans instructions "
                "peuvent suffire.\n"
                "Renvoie uniquement un objet JSON conforme au schéma joint, "
                "avec schema_version égal à 1."
            ),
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

    activities = session.activities.all()
    
    if request.method == 'POST':
        form = ActivityForm(request.POST, request.FILES)
        if form.is_valid():
            activity = form.save(commit=False)
            activity.save()
            activity.sessions.add(session)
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

    if session.sequence.status != "EN_COURS":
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
def move_session(request, session_id, direction):
    """
    Moves a session up or down by swapping its order with its neighbor.
    """
    from django.db import transaction
    
    session = get_object_or_404(Session, id=session_id, sequence__creator=request.user)

    if session.sequence.status != "EN_COURS":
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
            
            # 1. On place la séance dans un ordre temporaire négatif (libre)
            session.order = -1
            session.save()
            
            # 2. On met le voisin à la place de la séance
            neighbor.order = current_order
            neighbor.save()
            
            # 3. On met la séance à la place du voisin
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

    if session.sequence.status != "EN_COURS":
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

