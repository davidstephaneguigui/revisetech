from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.decorators import is_teacher
from apps.learning.catalogue import can_catalogue_access_activity
from apps.pedagogy.models import Activity, Session, SessionActivity

from ..cloning import clone_activity
from ..forms import LocalActivityForm
from ..models import ActivitySelection, Classe
from ..utils import prepare_session_url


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


@require_POST
@login_required
@is_teacher
def import_global_activity(request, activity_id):
    global_activity = get_object_or_404(Activity, id=activity_id, is_local=False)
    
    # On récupère la séance d'origine pour la redirection
    session = global_activity.sessions.first()
    
    # On crée la copie locale
    local_activity = clone_activity(global_activity, creator=request.user)

    # On la lie à la séance d'origine pour qu'elle apparaisse dans la préparation
    if session:
        SessionActivity.objects.create(
            session=session,
            activity=local_activity,
            is_validated=True,
            validated_by=request.user,
            validated_at=timezone.now(),
        )
        
    # On demande à l'enseignant de choisir sa classe (pour l'instant, on prend la première)
    # Idéalement, il faudrait un select, mais en TGV on fait au plus simple pour tester
    classe = request.user.main_classes.first()
    if classe:
        local_activity.classe = classe
        local_activity.save()
        
        messages.success(request, f"L'activité a été ajoutée à votre classe {classe.name}.")
        return redirect('prepare_session', class_id=classe.id, session_id=session.id)
    
    messages.error(request, "Vous n'avez pas de classe pour ajouter cette activité.")
    return redirect('activity_bank')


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

