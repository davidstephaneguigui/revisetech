import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from ai_services.services import GenerationError
from apps.accounts.decorators import is_teacher
from apps.authoring.forms import ActivityGenerationForm
from apps.authoring.generation import generate_document
from apps.learning.catalogue import can_catalogue_access_activity
from apps.pedagogy.models import Activity, Session, SessionActivity
from apps.pedagogy.services import create_activity_questions

from ..cloning import clone_activity
from ..forms import LocalActivityForm
from ..models import ActivitySelection, Classe
from ..utils import get_assignable_sequences, prepare_session_url


@login_required
@is_teacher
def create_local_activity(request, class_id, session_id):
    classe = get_object_or_404(Classe, id=class_id, main_teacher=request.user)
    session = get_object_or_404(Session, id=session_id)
    
    if request.method == 'POST':
        form = LocalActivityForm(request.POST)
        if form.is_valid():
            activity = form.save(commit=False)
            activity.is_local = True
            activity.creator = request.user
            activity.classe = classe

            # 1. On sauvegarde d'abord l'activité en base de données
            activity.save()

            generated_questions = request.POST.get("generated_questions")
            if generated_questions:
                try:
                    questions = json.loads(generated_questions)
                except (TypeError, ValueError):
                    questions = []
                if isinstance(questions, list):
                    try:
                        create_activity_questions(activity, questions)
                    except (KeyError, TypeError, AttributeError):
                        pass

            # 2. L'enseignant l'ajoute à son programme : le lien est validé
            SessionActivity.objects.create(
                session=session,
                activity=activity,
                is_validated=True,
                validated_by=request.user,
                validated_at=timezone.now(),
            )
            
            messages.success(request, "L'activité locale a été ajoutée à cette séance.")
            return redirect(prepare_session_url(classe, session, request.GET.get('depuis', '')))
    else:
        form = LocalActivityForm()

    origin = request.GET.get('depuis', '')
    return render(request, 'classroom/create_local_activity.html', {
        'form': form,
        'classe': classe,
        'session': session,
        'origin_query': f'?depuis={origin}' if origin == 'preparation' else '',
    })


@login_required
@is_teacher
def local_activity_generation(request, class_id, session_id):
    """Generate an activity that prefills the local activity form."""
    classe = get_object_or_404(Classe, id=class_id, main_teacher=request.user)
    session = get_object_or_404(
        Session,
        pk=session_id,
        sequence__classes=classe,
        sequence__in=get_assignable_sequences(request.user),
    )
    origin = request.GET.get("depuis", "")
    origin_query = f"?depuis={origin}" if origin == "preparation" else ""

    if request.method == "POST":
        form = ActivityGenerationForm(request.POST, request.FILES)
        if form.is_valid():
            sequence = session.sequence
            context = (
                f"Classe : {classe.name}\n"
                f"Séquence : {sequence.name}\n"
                f"Objectifs de la séquence : "
                f"{sequence.objectives or 'non renseignés'}\n"
                f"Séance : {session.name}\n"
                f"Objectif de la séance : "
                f"{session.objective or 'non renseigné'}\n"
                "Activité locale d’enseignant : is_challenge doit valoir false."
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
                questions = data.get("questions", [])
                return render(
                    request,
                    "classroom/create_local_activity.html",
                    {
                        "form": LocalActivityForm(
                            initial={
                                "title": data["title"].strip(),
                                "activity_type": data["type"],
                                "content": data.get("content", "") or "",
                            }
                        ),
                        "classe": classe,
                        "session": session,
                        "origin_query": origin_query,
                        "generated_questions": questions,
                        "generated_questions_json": json.dumps(questions),
                    },
                )
    else:
        form = ActivityGenerationForm()

    return render(
        request,
        "authoring/generation_form.html",
        {
            "page_title": "Générer une activité locale",
            "page_lead": (
                "Une activité à préparer pour cette séance ? Déposez le "
                "document qui la décrit : l’IA propose un titre, un type, "
                "le contenu ou les questions. Rien n’est enregistré avant "
                "votre relecture dans le formulaire de l’activité locale."
            ),
            "form": form,
            "submit_label": "Générer l’activité",
            "back_url": (
                reverse("create_local_activity", args=[classe.pk, session.pk])
                + origin_query
            ),
            "back_label": "Retour à l’activité locale",
        },
    )


@login_required
@is_teacher
def edit_local_activity(request, class_id, session_id, activity_id):
    """Edit a class-local activity from one of its session preparation rows."""
    classe = get_object_or_404(Classe, id=class_id, main_teacher=request.user)
    session = get_object_or_404(Session, id=session_id, sequence__classes=classe)
    activity = get_object_or_404(
        Activity,
        id=activity_id,
        is_local=True,
        classe=classe,
        sessions=session,
    )

    if request.method == "POST":
        form = LocalActivityForm(request.POST, instance=activity)
        if form.is_valid():
            form.save()
            messages.success(request, "L'activité locale a été modifiée.")
            return redirect(
                prepare_session_url(
                    classe,
                    session,
                    request.GET.get("depuis", ""),
                )
            )
    else:
        form = LocalActivityForm(instance=activity)

    origin = request.GET.get("depuis", "")
    return render(
        request,
        "classroom/edit_local_activity.html",
        {
            "form": form,
            "classe": classe,
            "session": session,
            "activity": activity,
            "origin_query": (
                f"?depuis={origin}" if origin == "preparation" else ""
            ),
        },
    )


@require_POST
@login_required
@is_teacher
def import_global_activity(request, activity_id):
    global_activity = get_object_or_404(Activity, id=activity_id, is_local=False)

    class_id = request.POST.get("class_id")
    if not class_id:
        messages.error(request, "Choisissez une classe avant d'utiliser cette activité.")
        return redirect("teacher:activity_bank")

    session_id = request.POST.get("session_id")
    if not session_id or not str(session_id).isdigit():
        messages.error(request, "Choisissez une séance avant d'utiliser cette activité.")
        return redirect("teacher:activity_bank")

    classe = get_object_or_404(Classe, id=class_id, main_teacher=request.user)
    session = Session.objects.filter(
        pk=session_id,
        sequence_id__in=global_activity.sessions.values("sequence_id"),
        sequence__in=get_assignable_sequences(request.user),
        sequence__classes=classe,
    ).first()
    if session is None:
        messages.error(
            request,
            f"La séance choisie n'est pas disponible pour la classe {classe.name}.",
        )
        return redirect("teacher:activity_bank")

    local_activity = clone_activity(global_activity, creator=request.user, classe=classe)
    SessionActivity.objects.create(
        session=session,
        activity=local_activity,
        is_validated=True,
        validated_by=request.user,
        validated_at=timezone.now(),
    )
    messages.success(
        request,
        f"L'activité a été ajoutée à la séance « {session.name} » "
        f"de votre classe {classe.name}.",
    )
    return redirect("prepare_session", class_id=classe.id, session_id=session.id)


@require_POST
@login_required
@is_teacher
def toggle_activity_usage(request, class_id, activity_id):
    classe = get_object_or_404(Classe, id=class_id, main_teacher=request.user)
    
    selection, created = ActivitySelection.objects.get_or_create(
        classe=classe, 
        activity_id=activity_id
    )
    
    selection.is_used = not selection.is_used
    selection.save()
    
    return JsonResponse({'status': 'success', 'is_used': selection.is_used})


@require_POST
@login_required
@is_teacher
def move_activity(request, class_id, session_id, activity_id, direction):
    classe = get_object_or_404(Classe, id=class_id, main_teacher=request.user)
    session = get_object_or_404(Session, id=session_id)
    
    activities = session.activities.all()
    
    for act in activities:
        ActivitySelection.objects.get_or_create(classe=classe, activity=act)
        
    selections = list(ActivitySelection.objects.filter(classe=classe, activity__in=activities).order_by('order', 'id'))
    
    for i, sel in enumerate(selections):
        if sel.order != i:
            sel.order = i
            sel.save()
            
    current_idx = next((i for i, s in enumerate(selections) if s.activity_id == int(activity_id)), None)
    
    if current_idx is not None:
        if direction == 'up' and current_idx > 0:
            swap_idx = current_idx - 1
        elif direction == 'down' and current_idx < len(selections) - 1:
            swap_idx = current_idx + 1
        else:
            return redirect(prepare_session_url(classe, session, request.GET.get('depuis', '')))
            
        selections[current_idx].order, selections[swap_idx].order = selections[swap_idx].order, selections[current_idx].order
        selections[current_idx].save()
        selections[swap_idx].save()
        
    return redirect(prepare_session_url(classe, session, request.GET.get('depuis', '')))


@require_POST
@login_required
@is_teacher
def add_existing_activity(request, class_id, session_id):
    classe = get_object_or_404(Classe, id=class_id, main_teacher=request.user)
    session = get_object_or_404(Session, id=session_id)
    
    activity_id = request.POST.get('global_activity_id')
    if not activity_id:
        messages.error(request, "Veuillez sélectionner une activité.")
        return redirect(prepare_session_url(classe, session, request.GET.get('depuis', '')))

    original_activity = get_object_or_404(Activity, id=activity_id, is_local=False)

    if not can_catalogue_access_activity(original_activity):
        messages.error(
            request,
            "Cette activité n'appartient pas au référentiel validé.",
        )
        return redirect(prepare_session_url(classe, session, request.GET.get('depuis', '')))
    
    # On clone l'activité pour en faire une activité locale à la classe
    new_activity = clone_activity(
        original_activity,
        creator=request.user,
        classe=classe,
    )
    # On l'attache à la séance et on valide le lien
    SessionActivity.objects.create(
        session=session,
        activity=new_activity,
        is_validated=True,
        validated_by=request.user,
        validated_at=timezone.now(),
    )
    
    messages.success(request, f"L'activité '{original_activity.title}' a été ajoutée à votre séance.")
    return redirect(prepare_session_url(classe, session, request.GET.get('depuis', '')))

