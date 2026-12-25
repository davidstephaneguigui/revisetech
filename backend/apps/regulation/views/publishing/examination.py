from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.decorators import is_regulator, is_teacher
from apps.classroom.utils import compute_sequence_stats
from apps.pedagogy.models import Sequence, Session


@login_required
@is_teacher
def sequence_stats(request, sequence_id):
    sequence = get_object_or_404(Sequence, id=sequence_id)
    
    # Safety: accessible to Teachers, Regulators and Administrators only
    user = request.user
    is_regulator = user.groups.filter(name__in=['Régulateur', 'Administrateur']).exists()
    is_teacher = user.groups.filter(name='Enseignant').exists()

    if not (is_regulator or is_teacher):
        return redirect('dashboard_home')

    # --- SECURITY 3.6: A teacher only sees their own classes ---
    if is_regulator:
        classes = sequence.classes.all()
    else:
        classes = sequence.classes.filter(main_teacher=user)

    # Global stats (note: for a teacher this is the sequence-wide total; it could be limited to their classes if desired)
    global_avg, global_min, global_max, global_count = compute_sequence_stats(sequence)

    # Stats per class (authorized classes only)
    classes_stats = []
    for classe in classes:
        avg, min_s, max_s, count = compute_sequence_stats(sequence, classe)
        classes_stats.append({
            'classe': classe,
            'avg': avg,
            'min': min_s,
            'max': max_s,
            'count': count
        })

    context = {
        'sequence': sequence,
        'global_avg': global_avg,
        'global_min': global_min,
        'global_max': global_max,
        'global_count': global_count,
        'classes_stats': classes_stats,
    }
    return render(request, 'publishing/sequence_stats.html', context)


@login_required
@is_regulator
def regulator_sequence_exam(request, sequence_id):
    sequence = get_object_or_404(Sequence, id=sequence_id)
    exam_type = request.GET.get('type', 'to_publish')

    if exam_type == 'validated' or sequence.status == 'VALIDATED':
        section_label = 'Séquences validées'
        section_url = reverse('regulator_validated')
    else:
        section_label = 'À valider'
        section_url = reverse('regulator_to_validate')

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('regulator_space_home')},
        {'label': section_label, 'url': section_url},
        {'label': sequence.name, 'url': None},
    ]

    # Fetch regulators for the second-review request
    # (Exclude the first regulator if possible, otherwise take every regulator)
    User = get_user_model()
    available_regulators = User.objects.filter(groups__name='Régulateur')
    if sequence.first_regulator:
        available_regulators = available_regulators.exclude(id=sequence.first_regulator.id)

    context = {
        'sequence': sequence,
        'exam_type': exam_type,
        'section_label': section_label,
        'back_url': section_url,
        'breadcrumbs': breadcrumbs,
        'sessions': sequence.sessions.annotate(
            activity_count=Count('activities', distinct=True)
        ).order_by('order'),
        'available_regulators': available_regulators,
    }
    return render(request, 'publishing/regulator_sequence_exam.html', context)


@login_required
@is_regulator
def regulator_session_exam(request, session_id):
    """Display one session and its activities as collapsed panels."""
    session = get_object_or_404(
        Session.objects.select_related("sequence"),
        id=session_id,
    )
    sessions = session.activities.prefetch_related("questions__choices")

    return render(
        request,
        "publishing/regulator_session_exam.html",
        {
            "session": session,
            "sequence": session.sequence,
            "activities": sessions,
            "exam_type": request.GET.get("type", ""),
        },
    )


@require_POST
@login_required
@is_regulator
def set_sequence_program_rank(request, sequence_id):
    """Save or clear the default programme rank of a sequence."""
    sequence = get_object_or_404(Sequence, id=sequence_id)
    raw_rank = (request.POST.get("program_rank") or "").strip()

    if raw_rank:
        try:
            rank = int(raw_rank)
        except ValueError:
            rank = 0
        if rank < 1:
            messages.error(
                request,
                "Le rang doit être un nombre entier positif.",
            )
            return redirect(
                "regulator_sequence_exam",
                sequence_id=sequence.id,
            )
    else:
        rank = None

    sequence.program_rank = rank
    sequence.save(update_fields=["program_rank"])
    messages.success(request, "Le rang de programme a été enregistré.")
    return redirect("regulator_sequence_exam", sequence_id=sequence.id)