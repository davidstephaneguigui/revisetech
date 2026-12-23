from statistics import median

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.accounts.decorators import is_teacher
from apps.learning.models import Result

from ..forms import ClasseForm, ClassSuggestionForm
from ..models import Classe
from ..utils import (
    class_tabs,
    get_class_sequence_scores,
    get_class_suggestable_activities,
    get_class_suggestable_sessions,
    get_student_global_progress,
    get_student_progress,
    progress_color,
    suggest_to_students,
)


@login_required
@is_teacher
def teacher_results(request):
    """Show the average, median and headcounts of the teacher's classes."""
    classes = Classe.objects.filter(main_teacher=request.user)
    students = list(
        get_user_model().objects
        .filter(student_classes__main_teacher=request.user)
        .distinct()
        .order_by('username')
    )

    scores = []
    for student in students:
        progress = get_student_global_progress(student)
        if progress['has_results']:
            scores.append(progress['percent'])

    done = (
        Result.objects
        .filter(student__student_classes__main_teacher=request.user)
        .values('student_id', 'activity_id')
        .distinct()
        .count()
    )
    per_student = round(done / len(scores), 1) if scores else None

    average = round(sum(scores) / len(scores), 1) if scores else None
    middle = round(median(scores), 1) if scores else None

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Résultats', 'url': None},
    ]
    context = {
        'results_classes': classes.order_by('name'),
        'classes_count': classes.count(),
        'students_count': len(students),
        'students_with_result': len(scores),
        'active_students': len(scores),
        'activities_done': done,
        'activities_per_student': per_student,

        # No duration is recorded yet; the arena will feed this later.
        'average_duration': None,
        'general_average': average,
        'general_color': progress_color(average) if average is not None else None,
        'median': middle,
        'median_color': progress_color(middle) if middle is not None else None,
        'stats': {
            'average': average,
            'color': progress_color(average) if average is not None else None,
            'active_students': len(scores),
            'students_count': len(students),
            'activities_done': done,
            'activities_per_student': per_student,
            'average_duration': None,
        },
        'breadcrumbs': breadcrumbs,
    }
    return render(request, 'classroom/teacher_results.html', context)



@login_required
@is_teacher
def student_results_index(request):
    """List the students of the teacher's classes with their average."""
    own_classes = list(
        Classe.objects.filter(main_teacher=request.user).order_by('name')
    )
    selected_class = None
    class_id = request.GET.get('classe')
    if class_id:
        selected_class = get_object_or_404(
            Classe, pk=class_id, main_teacher=request.user
        )
    scope = [selected_class] if selected_class else own_classes
    students = (
        get_user_model().objects
        .filter(student_classes__in=scope)
        .distinct()
        .order_by('username')
        .prefetch_related(
            Prefetch(
                'student_classes',
                queryset=Classe.objects.filter(
                    pk__in=[classe.pk for classe in scope]
                ),
                to_attr='teacher_classes',
            )
        )
    )

    student_data = []
    for student in students:
        progress = get_student_progress(student)
        student_data.append({
            'student': student,
            'classes': student.teacher_classes,
            'score': progress['percent'] if progress['has_results'] else None,
            'color': progress['color'],
            'progress': progress,
        })

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Résultats', 'url': reverse('teacher:results')},
        {
            'label': 'Par élève',
            'url': (
                reverse('teacher:student_results_index')
                if selected_class else None
            ),
        },
    ]
    if selected_class:
        breadcrumbs.append(
            {'label': selected_class.name, 'url': None}
        )
    context = {
        'classe': selected_class,
        'results_classes': own_classes,
        'student_data': student_data,
        'students_count': len(student_data),
        'breadcrumbs': breadcrumbs,
    }
    return render(request, 'classroom/teacher_results_students.html', context)



@login_required
@is_teacher
def class_results(request, class_id):
    # Sécurité : On vérifie que la classe appartient bien à l'enseignant connecté
    classe = get_object_or_404(Classe, id=class_id, main_teacher=request.user)

    # On récupère les élèves triés par ordre alphabétique
    students = classe.students.all().order_by('username')

    assigned_sequences = list(
        classe.sequences.select_related("chapter").order_by(
            "chapter__name", "chapter_id", "name", "id"
        )
    )
    sequence_scores = get_class_sequence_scores(classe, assigned_sequences)

    # On prépare les données pour le template
    student_data = []
    for student in students:
        progress = get_student_global_progress(student)
        per_sequence = sequence_scores.get(student.id, {})
        student_data.append({
            'student': student,
            'score': progress['percent'] if progress['has_results'] else None,
            'color': progress['color'],
            'progress': progress,
            'sequence_scores': [
                {
                    'sequence': sequence,
                    'score': per_sequence.get(sequence.id),
                    'color': (
                        progress_color(per_sequence[sequence.id])
                        if sequence.id in per_sequence else None
                    ),
                }
                for sequence in assigned_sequences
            ],
        })

    form = ClassSuggestionForm(request.POST or None)
    form.fields["session"].queryset = get_class_suggestable_sessions(
        classe
    ).order_by("sequence__name", "order")

    form.fields["activity"].queryset = get_class_suggestable_activities(classe)    

    class_scores = [
        data['score'] for data in student_data if data['score'] is not None
    ]
    class_average = round(sum(class_scores) / len(class_scores), 1) if class_scores else None
    class_done = (
        Result.objects
        .filter(student__in=students)
        .values('student_id', 'activity_id')
        .distinct()
        .count()
    )
    stats = {
        'average': class_average,
        'color': progress_color(class_average) if class_average is not None else None,
        'active_students': len(class_scores),
        'students_count': len(student_data),
        'activities_done': class_done,
        'activities_per_student': (
            round(class_done / len(class_scores), 1) if class_scores else None
        ),
        'average_duration': None,
    }

    # Curation par défaut : les élèves sous 50 % de progression sont cochés.
    audience = "selected"
    selected_student_ids = {
        data['student'].id
        for data in student_data
        if data['score'] is not None and data['score'] < 50
    }

    if request.method == "POST":
        audience = request.POST.get("audience", "selected")
        if audience == "all":
            selected_student_ids = {
                data['student'].id for data in student_data
            }
        else:
            selected_student_ids = {
                int(value)
                for value in request.POST.getlist("students")
                if value.isdigit()
            }
        selected_students = [
            data['student'] for data in student_data
            if data['student'].id in selected_student_ids
        ]

        if form.is_valid() and selected_students:
            suggest_to_students(
                classe,
                request.user,
                selected_students,
                activity=form.cleaned_data["activity"],
                session=form.cleaned_data["session"],
                message=form.cleaned_data["message"] or "",
            )
            messages.success(
                request,
                f"La suggestion a bien été envoyée à {classe.name}.",
            )
            return redirect('class_results', class_id=classe.id)

        messages.error(
            request,
            "Choisissez une activité ou une séance et au moins un élève.",
        )

    classes = Classe.objects.filter(main_teacher=request.user).order_by('name')

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes Classes', 'url': reverse('teacher_classes')},
        {'label': classe.name, 'url': reverse('class_detail', args=[classe.id])}, # <-- ICI
        {'label': 'Résultats', 'url': None}
    ]

    context = {
        'classe': classe,
        'classes': classes,
        'student_data': student_data,
        'form': form,
        'selected_student_ids': selected_student_ids,
        'audience' : audience,
        'stats': stats,
        'class_tabs': class_tabs(request.user, classe, 'results'),
        'tab_actions': [
            {
                'label': 'Résultats par élève',
                'url': (
                    f"{reverse('teacher:student_results_index')}"
                    f"?classe={classe.id}"
                ),
                'css': 'btn-outline-primary',
            },
            {
                'label': 'Résultats globaux',
                'url': reverse('teacher:results'),
                'css': 'btn-outline-secondary',
            },
            {
                'label': 'Suggérer',
                'modal': 'classSuggestionModal',
                'css': 'btn-warning',
            },
        ],
        'hide_class_form': True,
        'class_form': ClasseForm(),
        'breadcrumbs': breadcrumbs
    }
    return render(request, 'classroom/class_results.html', context)

