from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.accounts.activation import issue_student_activation
from apps.accounts.decorators import is_teacher
from apps.accounts.invitations import invite_student
from apps.accounts.models import StudentInvitation
from apps.classroom.utils import (
    class_tabs,
    get_student_progress,
    get_suggestable_activities,
    get_suggestable_sessions,
)
from apps.learning.models import (
    Result,
    StudentSequencePlan,
    StudentSessionPlan,
    WhiteboardSubmission,
)
from apps.learning.scoring import sequence_progress, summarize_sequences
from apps.pedagogy.models import Activity, Sequence

from ..forms import SuggestionForm
from ..models import Classe, Suggestion


@never_cache
@login_required
@is_teacher
@require_POST
def generate_student_activation(request, student_id):
    """Generate and display a temporary activation code for a student."""
    student = get_object_or_404(get_user_model(), pk=student_id)
    code = issue_student_activation(request.user, student.pk)

    return render(
        request,
        "classroom/student_activation_code.html",
        {"student": student, "activation_code": code},
    )


@never_cache
@login_required
@is_teacher
@require_POST
def resend_student_invitation(request, student_id):
    """Send a fresh e-mail invitation to a provisional student."""
    student = get_object_or_404(get_user_model(), pk=student_id)
    if not student.student_classes.filter(main_teacher=request.user).exists():
        return HttpResponseForbidden("Vous n’avez pas accès à cet élève.")
    try:
        invite_student(request, student)
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        messages.success(
            request,
            f"Une nouvelle invitation a été envoyée à {student.email}.",
        )
    return redirect("student_profile", student_id=student.pk)


@login_required
@is_teacher
def student_profile(request, student_id):
    User = get_user_model()
    student = get_object_or_404(User, id=student_id)
    
    # Safety check: verify the student belongs to one of the teacher's classes
    teacher_classes = Classe.objects.filter(main_teacher=request.user, students=student)
    if not teacher_classes.exists():
        return HttpResponseForbidden("Vous n'avez pas accès à cet élève.")
    
    classe = teacher_classes.first() # For the breadcrumbs

    # 1. Full results history
    results = Result.objects.filter(student=student).order_by('-id')

    # 2. Progress by subject
    matieres = {}
    for res in results:
        if not res.activity:
            continue
        try:
            matiere = (
                res.activity.sessions.first().sequence.chapter.matiere
            )
        except Exception:
            continue
        matieres[matiere.pk] = matiere

    subjects_breakdown = []
    for matiere in sorted(matieres.values(), key=lambda item: item.name):
        sequences = Sequence.objects.filter(
            chapter__matiere=matiere,
            classes__students=student,
            status="VALIDATED",
        ).distinct()
        summary = summarize_sequences(student, sequences)
        if not summary["has_results"]:
            continue
        subjects_breakdown.append({
            'name': matiere.name,
            'percent': summary['percent'],
            'points_earned': summary['points_earned'],
            'points_total': summary['points_total'],
            'credits_earned': summary['credits_earned'],
            'credits_total': matiere.credits_total,
            'color': summary['color'],
            'band': summary['band']['label'],
        })

    # 3. Les suggestions
    suggestions = Suggestion.objects.filter(student=student).order_by('-id')

    form = SuggestionForm(request.POST or None)
    form.fields["activity"].queryset = get_suggestable_activities(student).order_by(
        "title"
    )
    form.fields["session"].queryset = get_suggestable_sessions(student).order_by(
        "sequence__name", "order"
    )

    if request.method == "POST" and form.is_valid():
        suggestion = form.save(commit=False)
        suggestion.teacher = request.user
        suggestion.student = student
        suggestion.save()
        messages.success(
            request,
            f"La suggestion a bien été envoyée à {student.username}.",
        )
        return redirect('student_profile', student_id=student.id)

    # 4. What the student postponed, limited to the teacher's classes
    postponed_sequences = (
        StudentSequencePlan.objects.filter(
            student=student,
            is_postponed=True,
            sequence__classes__in=teacher_classes,
        )
        .select_related("sequence__chapter")
        .order_by("sequence__chapter__name", "sequence__name", "sequence__pk")
        .distinct()
    )
    postponed_sessions = (
        StudentSessionPlan.objects.filter(
            student=student,
            is_postponed=True,
            session__sequence__classes__in=teacher_classes,
        )
        .select_related("session__sequence")
        .order_by("session__sequence__name", "session__order", "session__pk")
        .distinct()
    )
    
    # Fil d'Ariane
    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes Élèves', 'url': reverse('student_directory')},
        {'label': classe.name, 'url': reverse('class_results', args=[classe.id])},
        {'label': student.username, 'url': None}
    ]

    context = {
        'student': student,
        'results': results,
        'subjects_breakdown': subjects_breakdown,
        'suggestions': suggestions,
        'form': form,
        'postponed_sequences': postponed_sequences,
        'postponed_sessions': postponed_sessions,
        'attempt_count': results.count(),
        'invitation': StudentInvitation.objects.filter(student=student).first(),
        'can_resend_invitation': bool(student.email) and (
            not student.is_active or not student.has_usable_password()
        ),
        'breadcrumbs': breadcrumbs
    }
    return render(request, 'classroom/student_profile.html', context)


@login_required
def student_results(request, student_id):
    """
    Display the results of a specific student and handle sending suggestions.
    """
    User = get_user_model()
    student = get_object_or_404(User, id=student_id)
    
    # Find this student's class managed by the logged-in teacher
    classe = Classe.objects.filter(main_teacher=request.user, students=student).first()
    
    if not classe:
        messages.error(request, "Vous n'avez pas accès aux résultats de cet élève.")
        return redirect('teacher_classes')

    results = list(
        Result.objects
        .filter(student=student)
        .select_related('activity')
        .prefetch_related('activity__sessions__sequence')
        .order_by('-date_attempt')
    )
    
    form = SuggestionForm(request.POST or None)
    form.fields["activity"].queryset = get_suggestable_activities(student).order_by("title")
    form.fields["session"].queryset = get_suggestable_sessions(student).order_by(
        "sequence__name", "order"
    )

    session_form = SuggestionForm()
    session_form.fields["session"].queryset = form.fields["session"].queryset
    session_form.fields["message"].widget.attrs.update({
        'id': 'id_message_seance',
        'rows': 3,
        'class': 'form-control',
        'placeholder': 'Ex: Revois cette séance avant le contrôle.',
    })

    if request.method == 'POST' and form.is_valid():
        suggestion = form.save(commit=False)
        suggestion.teacher = request.user
        suggestion.student = student
        suggestion.save()
        messages.success(request, f"La suggestion a bien été envoyée à {student.username}.")
        return redirect('student_results', student_id=student.id)

    stats = get_student_progress(student)

    sequences = {}
    for result in results:
        sessions = list(result.activity.sessions.all())
        if not sessions:
            continue
        sequence = sessions[0].sequence
        sequences[sequence.id] = sequence

    chart = []
    for sequence in sorted(sequences.values(), key=lambda item: item.name):
        progress = sequence_progress(student, sequence)
        if not progress["has_results"]:
            continue
        chart.append({
            'label': sequence.name,
            'percent': progress['percent'],
            'color': progress['band']['color'],
        })

    results_list_url = (
        f"{reverse('teacher:student_results_index')}?classe={classe.id}"
    )
    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Résultats', 'url': reverse('teacher:results')},
        {'label': 'Par élève', 'url': reverse('teacher:student_results_index')},
        {'label': classe.name, 'url': results_list_url},
        {'label': f'Résultats : {student.username}', 'url': None},
    ]

    context = {
        'student': student,
        'classe': classe,
        'results': results,
        'stats': stats,
        'chart': chart,
        'form': form,
        'session_form': session_form,
        'results_list_url': results_list_url,
        'breadcrumbs': breadcrumbs,
    }
    
    return render(request, 'classroom/student_results.html', context)


@login_required
@is_teacher
def student_directory(request):
    query = request.GET.get('q', '')
    
    # Fetch every student in at least one of this teacher's classes
    User = get_user_model()
    students = User.objects.filter(
        student_classes__main_teacher=request.user
    ).distinct().order_by('username')

    # Filtre de recherche
    if query:
        students = students.filter(
            Q(username__icontains=query) | 
            Q(first_name__icontains=query) | 
            Q(last_name__icontains=query)
        )

    default_class = (
        Classe.objects
        .filter(main_teacher=request.user)
        .order_by('name', 'id')
        .first()
    )
    enrollment_url = reverse('student_enrollment')
    if default_class:
        enrollment_url = f"{enrollment_url}?class_id={default_class.id}"

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes Élèves', 'url': None}
    ]

    context = {
        'students': students,
        'query': query,
        'enrollment_url': enrollment_url,
        'class_tabs': class_tabs(request.user, section='students'),
        'hide_class_form': True,
        'breadcrumbs': breadcrumbs
    }
    return render(request, 'classroom/student_directory.html', context)


@login_required
@is_teacher
def teacher_whiteboard(request, student_id, activity_id):
    """Display one student's submitted whiteboard in read-only mode."""
    student = get_object_or_404(get_user_model(), id=student_id)
    classe = Classe.objects.filter(
        main_teacher=request.user,
        students=student,
    ).first()
    if classe is None:
        raise Http404("Vous n'avez pas accès à cet élève.")

    activity = get_object_or_404(
        Activity,
        pk=activity_id,
        activity_type="WHITEBOARD",
    )
    submission = get_object_or_404(
        WhiteboardSubmission,
        student=student,
        activity=activity,
    )

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Résultats', 'url': reverse('teacher:results')},
        {'label': 'Par élève', 'url': reverse('teacher:student_results_index')},
        {
            'label': classe.name,
            'url': (
                f"{reverse('teacher:student_results_index')}"
                f"?classe={classe.id}"
            ),
        },
        {
            'label': f'Résultats : {student.username}',
            'url': reverse('student_results', args=[student.id]),
        },
        {'label': f'Tableau : {activity.title}', 'url': None},
    ]

    return render(
        request,
        "classroom/teacher_whiteboard.html",
        {
            "student": student,
            "activity": activity,
            "submission": submission,
            "breadcrumbs": breadcrumbs,
        },
    )
