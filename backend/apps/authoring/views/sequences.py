from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.forms import inlineformset_factory
from django.http import FileResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from ai_services.services import GenerationError
from apps.accounts.decorators import is_designer
from apps.pedagogy.models import Chapter, PlannedSession, Sequence
from apps.pedagogy.services import fork_sequence, is_sequence_read_only
from apps.regulation import workflow

from ..forms import (
    PlannedSessionForm,
    SequenceGenerationForm,
    SequenceImportForm,
    SequenceIntentionForm,
    SessionCreationForm,
    SessionImportForm,
    SessionsGenerationForm,
)
from ..generation import generate_document
from ..importing import (
    append_sessions,
    import_sequence_full_plan,
    import_sequence_plan,
)
from ..models import ActivityProposal
from ..prompts import prompt_text


@login_required
@is_designer
def designer_chapter_detail(request, chapter_id):
    """Level 2: list of sequences in a specific chapter."""
    chapter = get_object_or_404(Chapter, id=chapter_id)
    sequences = Sequence.objects.filter(chapter=chapter, creator=request.user).order_by('name')
    
    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mon Atelier', 'url': reverse('designer_dashboard')},
        {'label': chapter.name, 'url': None}
    ]
    
    context = {
        'chapter': chapter,
        'sequences': sequences,
        'breadcrumbs': breadcrumbs,
        'pending_proposals_count': ActivityProposal.objects.filter(status='PENDING').count(),
    }
    return render(request, 'authoring/designer_chapter_detail.html', context)


@login_required
@is_designer
def create_sequence(request):
    if request.method == 'POST':
        name = request.POST.get('name')
        chapter_id = request.POST.get('chapter')
        
        if name and chapter_id:
            try:
                chapter = Chapter.objects.get(id=chapter_id)
                Sequence.objects.create(
                    name=name,
                    chapter=chapter,
                    creator=request.user,
                    status='DRAFT'
                )
                messages.success(request, "Séquence créée avec succès.")
            except Chapter.DoesNotExist:
                messages.error(request, "Chapitre introuvable.")
        else:
            messages.error(request, "Erreur : tous les champs sont requis.")
            
        return redirect('designer_dashboard')
    return redirect('designer_dashboard')


@login_required
@is_designer
def construction_guide(request):
    """Display the guide and import a sequence with its ordered sessions."""

    if request.method == "GET" and request.GET.get("download") == "schema":
        schema_path = (
            Path(__file__).resolve().parents[1]
            / "schemas"
            / "sequence-full.schema.json"
        )
        return FileResponse(
            schema_path.open("rb"),
            as_attachment=True,
            filename=schema_path.name,
            content_type="application/json",
        )
    
    form = SequenceImportForm(
        request.POST if request.method == "POST" else None
    )

    if request.method == "POST" and form.is_valid():
        plan = form.cleaned_data["sequence_json"]
        if "sessions" in plan:
            sequence = import_sequence_full_plan(
                request.user,
                form.cleaned_data["chapter"],
                plan,
            )
        else:
            sequence = import_sequence_plan(
                request.user,
                form.cleaned_data["chapter"],
                plan,
            )

        messages.success(request, "La séquence a été importée en brouillon.")
        return redirect("manage_sequence", sequence_id=sequence.pk)

    return render(
        request,
        "authoring/construction_guide.html",
        {
            "page_title": "Schéma et prompt de la séquence complète",
            "import_form": form,
            "import_button": "Créer le brouillon",
            "schema_filename": "sequence-full.schema.json",
            "import_prompt": prompt_text("sequence"),
            "simple_url": reverse("sequence_generation"),
            "simple_label": "Génération directe",
        },
    )


@login_required
@is_designer
def sequence_generation(request):
    """Generate a draft sequence from one editable document."""
    if request.method == "POST":
        form = SequenceGenerationForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                data = generate_document(
                    "sequence",
                    form.cleaned_data["document"],
                )
            except GenerationError as error:
                form.add_error(None, str(error))
            else:
                if isinstance(data, dict) and "sessions" in data:
                    sequence = import_sequence_full_plan(
                        request.user,
                        form.cleaned_data["chapter"],
                        data,
                    )
                else:
                    sequence = import_sequence_plan(
                        request.user,
                        form.cleaned_data["chapter"],
                        data,
                    )
                messages.success(
                    request,
                    "La séquence a été générée en brouillon. "
                    "Relisez-la avant de la soumettre.",
                )
                return redirect("manage_sequence", sequence_id=sequence.pk)
    else:
        form = SequenceGenerationForm()

    breadcrumbs = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
        {"label": "Atelier de conception", "url": reverse("designer_dashboard")},
        {"label": "Générer une séquence", "url": None},
    ]

    return render(
        request,
        "authoring/generation_form.html",
        {
            "page_title": "Générer une séquence",
            "page_lead": (
                "Un support de cours à transformer en séquence ? Déposez un "
                "document modifiable (Word, PowerPoint ou texte source, pas de "
                "PDF) : l’IA propose un titre, des objectifs et les séances qui "
                "s’enchaînent. Le brouillon est créé dans le chapitre choisi ; "
                "à vous de le relire et de l’ajuster avant toute soumission."
            ),
            "form": form,
            "submit_label": "Générer le brouillon",
            "back_url": reverse("designer_dashboard"),
            "back_label": "Retour à l’atelier",
            "advanced_url": reverse("construction_guide"),
            "advanced_label": "Méthode avancée : prompt et schéma",
            "breadcrumbs": breadcrumbs,
        },
    )


@login_required
@is_designer
def session_construction_guide(request, sequence_id):
    """Display the session guide and append imported sessions to the sequence."""
    editable_sequences = Sequence.objects.filter(
        creator=request.user,
        status__in=["DRAFT"],
    )
    sequence = get_object_or_404(editable_sequences, pk=sequence_id)

    if request.method == "GET" and request.GET.get("download") == "schema":
        schema_path = Path(__file__).resolve().parents[1] / "schemas" / "session.schema.json"
        return FileResponse(
            schema_path.open("rb"),
            as_attachment=True,
            filename=schema_path.name,
            content_type="application/json",
        )

    form = SessionImportForm(request.POST if request.method == "POST" else None)

    if request.method == "POST" and form.is_valid():
        append_sessions(request.user, sequence, form.cleaned_data["sessions_json"])

        messages.success(request, "Les séances ont été ajoutées à la séquence.")
        return redirect("manage_sequence", sequence_id=sequence.pk)

    return render(
        request,
        "authoring/construction_guide.html",
        {
            "page_title": "Schéma et prompt de séance",
            "import_form": form,
            "import_button": "Ajouter les séances",
            "schema_filename": "session.schema.json",
            "import_back_url": reverse("manage_sequence", args=[sequence.pk]),
            "import_back_label": "Retour à la séquence",
            "import_prompt": prompt_text("sessions"),
            "simple_url": reverse("sessions_generation", args=[sequence.pk]),
            "simple_label": "Génération directe",
        },
    )


@login_required
@is_designer
def sessions_generation(request, sequence_id):
    """Generate sessions to append to one draft sequence."""
    sequence = get_object_or_404(
        Sequence,
        pk=sequence_id,
        creator=request.user,
        status="DRAFT",
    )

    if request.method == "POST":
        form = SessionsGenerationForm(request.POST, request.FILES)
        if form.is_valid():
            existing = sequence.sessions.order_by("order")
            existing_lines = "\n".join(
                f"{session.order}. {session.name}" for session in existing
            )
            context = (
                f"Séquence : {sequence.name}\n"
                f"Objectifs de la séquence : "
                f"{sequence.objectives or 'non renseignés'}\n"
                f"Séances déjà présentes :\n"
                f"{existing_lines or 'aucune'}"
            )
            try:
                data = generate_document(
                    "sessions",
                    form.cleaned_data["document"],
                    context=context,
                )
            except GenerationError as error:
                form.add_error(None, str(error))
            else:
                append_sessions(request.user, sequence, data)
                messages.success(
                    request,
                    "Les séances ont été générées en brouillon. "
                    "Relisez-les avant de les soumettre.",
                )
                return redirect("manage_sequence", sequence_id=sequence.pk)
    else:
        form = SessionsGenerationForm()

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
        {"label": "Générer les séances", "url": None},
    ]

    return render(
        request,
        "authoring/generation_form.html",
        {
            "page_title": "Générer les séances",
            "page_lead": (
                "Plusieurs séances à ajouter à cette séquence ? Déposez le "
                "document qui les décrit : l’IA propose un découpage en "
                "séances qui complète celles déjà présentes. Tout arrive en "
                "brouillon : relisez, corrigez et complétez à votre rythme."
            ),
            "form": form,
            "submit_label": "Générer les séances",
            "back_url": reverse("manage_sequence", args=[sequence.pk]),
            "back_label": "Retour à la séquence",
            "advanced_url": reverse(
                "session_construction_guide",
                args=[sequence.pk],
            ),
            "advanced_label": "Méthode avancée : prompt et schéma",
            "breadcrumbs": breadcrumbs,
        },
    )


@login_required
@is_designer
def manage_sequence(request, sequence_id):
    """
    Display the sequence details and handle intention submission or session creation.
    """
    sequence = get_object_or_404(Sequence, id=sequence_id, creator=request.user)
    sessions = sequence.sessions.all()

    if request.method == "POST" and is_sequence_read_only(sequence):
        messages.error(
            request,
            "Cette séquence est validée ou archivée : elle est en lecture seule.",
        )
        return redirect("manage_sequence", sequence_id=sequence.pk)
    
    PlannedSessionFormSet = inlineformset_factory(
        Sequence, 
        PlannedSession, 
        form=PlannedSessionForm, 
        extra=1, 
        can_delete=True
    )
    
    intention_form = SequenceIntentionForm(instance=sequence)
    planned_sessions_formset = PlannedSessionFormSet(instance=sequence)
    session_form = SessionCreationForm()

    if request.method == "POST" and "delete_selected_sessions" in request.POST:
        selected_ids = set(request.POST.getlist("session_ids"))

        if not selected_ids:
            messages.error(request, "Cochez au moins une séance à supprimer.")
            return redirect("manage_sequence", sequence_id=sequence.pk)

        with transaction.atomic():
            sequence = Sequence.objects.select_for_update().get(pk=sequence.pk)
            ordered_sessions = list(
                sequence.sessions.select_for_update().order_by("order")
            )
            deletable_ids = {
                str(session.pk)
                for session in ordered_sessions
                if not session.is_validated
            }

            if (
                sequence.status not in {"DRAFT"}
                or not selected_ids.issubset(deletable_ids)
            ):
                messages.error(
                    request,
                    "Seules les séances en brouillon de cette séquence peuvent être supprimées.",
                )
                return redirect("manage_sequence", sequence_id=sequence.pk)

            remaining_sessions = []
            for session in ordered_sessions:
                if str(session.pk) in selected_ids:
                    session.delete()
                else:
                    remaining_sessions.append(session)

            for order, session in enumerate(remaining_sessions, start=1):
                if session.order != order:
                    session.order = order
                    session.save(update_fields=["order"])

            sequence.has_unreviewed_changes = True
            sequence.save(update_fields=["has_unreviewed_changes"])

        messages.success(request, "Les séances cochées ont été supprimées.")
        return redirect("manage_sequence", sequence_id=sequence.pk)
    
    if request.method == 'POST':
        # 1. Handle intention submission
        if "save_intention" in request.POST:
            intention_form = SequenceIntentionForm(request.POST, instance=sequence)

            if intention_form.is_valid():
                with transaction.atomic():
                    intention_form.save()

                messages.success(request, _("Les caractéristiques ont été enregistrées."))
                return redirect("manage_sequence", sequence_id=sequence.id)
        elif "submit_sequence" in request.POST:
            with transaction.atomic():
                sequence = get_object_or_404(
                    Sequence.objects.select_for_update(),
                    pk=sequence_id,
                    creator=request.user,
                )
                intention_form = SequenceIntentionForm(
                    request.POST,
                    instance=sequence,
                )

                if intention_form.is_valid():
                    if sequence.status != "DRAFT":
                        intention_form.add_error(
                            None, "Cette séquence n’est plus en brouillon."
                        )
                    else:
                        intention_form.save()
                        try:
                            workflow.apply(sequence, "submit_content", request.user)
                        except ValueError as error:
                            intention_form.add_error(None, str(error))
                        else:
                            messages.success(
                                request,
                                "La séquence a été soumise au régulateur pour validation.",
                            )
                            return redirect("manage_sequence", sequence_id=sequence.pk)
        
        # 2. Handle adding a new session after intention validation
        elif "add_session" in request.POST:
            if sequence.status != "DRAFT":
                messages.error(
                    request,
                    "Tu peux ajouter une séance uniquement lorsque la séquence est en cours.",
                )
                return redirect("manage_sequence", sequence_id=sequence.pk)            
            session_form = SessionCreationForm(request.POST)

            if session_form.is_valid():
                with transaction.atomic():
                    sequence = Sequence.objects.select_for_update().get(pk=sequence.pk)
                    ordered_sessions = list(sequence.sessions.order_by("order"))
                    last_position = len(ordered_sessions) + 1
                    position = session_form.cleaned_data["position"] or last_position

                    if position > last_position:
                        session_form.add_error(
                            "position",
                            f"Choisissez un rang entre 1 et {last_position}.",
                        )
                    else:
                        session = session_form.save(commit=False)
                        session.sequence = sequence

                        if position == last_position:
                            session.order = (
                                ordered_sessions[-1].order + 1 if ordered_sessions else 1
                            )
                        else:
                            following_sessions = ordered_sessions[position - 1:]
                            session.order = following_sessions[0].order

                            for following_session in reversed(following_sessions):
                                following_session.order += 1
                                following_session.save(update_fields=["order"])

                        session.save()
                        sequence.has_unreviewed_changes = True
                        sequence.save(update_fields=["has_unreviewed_changes"])

                        messages.success(request, "La séance a été ajoutée.")
                        return redirect("manage_sequence", sequence_id=sequence.id)

    review_actions = sequence.review_actions.all()    

    breadcrumbs = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
        {"label": "Mon Atelier", "url": reverse("designer_dashboard")},
        {
            "label": sequence.chapter.name,
            "url": reverse(
                "designer_chapter_detail",
                kwargs={"chapter_id": sequence.chapter_id},
            ),
        },
        {"label": sequence.name, "url": None},
    ]

    context = {
        'sequence': sequence,
        'sessions': sessions,
        'intention_form': intention_form,
        'planned_sessions_formset': planned_sessions_formset,
        'session_form': session_form,
        'review_actions' : review_actions,
        'breadcrumbs': breadcrumbs,
    }
    
    return render(request, 'authoring/manage_sequence.html', context)


@require_POST
@login_required
@is_designer
def save_sequence_characteristics(request, sequence_id):
    """Autosave the draft sequence characteristics before explicit save."""
    sequence = get_object_or_404(
        Sequence,
        pk=sequence_id,
        creator=request.user,
        status="DRAFT",
    )
    form = SequenceIntentionForm(request.POST, instance=sequence)
    for field in form.fields.values():
        field.required = False
    if not form.is_valid():
        return JsonResponse({"errors": form.errors}, status=400)
    form.save()
    return JsonResponse({"saved": True})


@require_POST
@login_required
@is_designer
def delete_sequence(request, sequence_id):
    """
    Allows the designer to delete a sequence ONLY if it is in DRAFT status.
    """
    sequence = get_object_or_404(Sequence, id=sequence_id, creator=request.user)
    
    if sequence.status == 'DRAFT':
        sequence.delete()
        messages.success(request, _("La séquence a été supprimée définitivement."))
        return redirect('designer_dashboard')
    else:
        messages.error(request, _("Vous ne pouvez pas supprimer une séquence qui est déjà engagée dans le processus de validation."))
        return redirect('manage_sequence', sequence_id=sequence.id)


@require_POST
@login_required
@is_designer
def create_variant(request, sequence_id):
    """Create an editable copy of a validated or archived sequence."""
    original = get_object_or_404(Sequence, id=sequence_id)

    if original.status not in {"VALIDATED", "ARCHIVED"}:
        messages.error(
            request,
            _("Seule une séquence validée ou archivée peut être reprise en variante."),
        )
        return redirect("designer_dashboard")

    variant = fork_sequence(
        original,
        request.user,
        request.POST.get("comment", ""),
    )
    messages.success(request, _("La variante a été créée."))
    return redirect("manage_sequence", sequence_id=variant.id)