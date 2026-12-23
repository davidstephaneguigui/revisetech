import csv
from collections import defaultdict
from itertools import count
from statistics import median
from unicodedata import normalize

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.accounts.decorators import can_enroll_as_student, is_teacher
from apps.learning.models import Result
from apps.pedagogy.models import Sequence

from ..enrollment import enroll_student, is_enrolled_in_another_class
from ..forms import AddStudentForm, ClasseForm, ClassSuggestionForm, ImportStudentsCSVForm
from ..models import Classe, SessionCompletion
from ..student_import import read_student_workbook
from ..utils import (
    class_color,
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
def class_detail(request, class_id, *, manage_sequences=False):
    """Show the class dashboard or its sequence management page."""
    classe = get_object_or_404(Classe, id=class_id, main_teacher=request.user)
    assigned_sequences = classe.sequences.select_related(
        "chapter", "chapter__matiere"
    ).order_by(
        "chapter__name", "chapter_id", "name", "id"
    )

    # Class suggestions are sent from a sequence page or the results page.

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes Classes', 'url': reverse('teacher_classes')},
        {'label': classe.name, 'url': None},
    ]

    template_name = 'classroom/class_hub.html'
    sequence_cards = []
    tab_actions = []
    if manage_sequences:
        template_name = 'classroom/class_sequences.html'
        breadcrumbs[-1]['url'] = reverse('class_detail', args=[classe.id])
        breadcrumbs.append({'label': 'Séquences', 'url': None})
        tab_actions = [
            {
                'label': 'Ajouter une séquence',
                'url': (
                    f"{reverse('teacher_catalogue_index')}?classe={classe.id}"
                ),
                'css': 'btn-primary',
            },
        ]
        students = list(classe.students.order_by('username'))
        worked = defaultdict(set)
        results = (
            Result.objects
            .filter(
                student__in=students,
                activity__session_activities__session__sequence__in=(
                    assigned_sequences
                ),
            )
            .values_list(
                'student_id',
                'activity__session_activities__session__sequence_id',
            )
            .distinct()
        )
        for student_id, sequence_id in results:
            worked[sequence_id].add(student_id)

        sequence_cards = [
            {
                'has_tracking': False,
                'sequence': sequence,
                'chapter': sequence.chapter,
                'session_count': sequence.sessions.count(),
                'classes': [],
                'work_lines': [
                    {
                        'classe': classe,
                        'worked': len(worked[sequence.id]),
                        'total': len(students),
                        'color': class_color(classe),
                        'students': [
                            student.username
                            for student in students
                            if student.id in worked[sequence.id]
                        ],
                    }
                ],
                'url': reverse(
                    'class_sequence_detail',
                    args=[classe.id, sequence.id],
                ),
            }
            for sequence in assigned_sequences
        ]

    context = {
        'classe': classe,
        'assigned_sequences': assigned_sequences,
        'sequence_cards': sequence_cards,
        'class_tabs': class_tabs(
            request.user,
            classe,
            'sequences' if manage_sequences else 'hub',
        ),
        'tab_actions': tab_actions,
        'hide_class_form': manage_sequences,
        'class_form': ClasseForm(),
        'breadcrumbs': breadcrumbs,
    }
    return render(request, template_name, context)


@login_required
@is_teacher
def student_enrollment(request, class_id=None):
    """Show the student enrollment page for a class owned by the teacher."""
    classes = Classe.objects.filter(main_teacher=request.user).order_by('name', 'pk')
    show_class_selector = class_id is None

    if show_class_selector:
        class_choices = list(classes)
        requested_id = request.GET.get('class_id')
        selected_class = next(
            (classe for classe in class_choices if str(classe.pk) == requested_id),
            None,
        )
        return_url = reverse('student_directory')
    else:
        class_choices = []
        selected_class = get_object_or_404(classes, pk=class_id)
        return_url = reverse('class_students', args=[selected_class.pk])
    students = selected_class.students.all().order_by('username') if selected_class else []

    return render(request, 'classroom/student_enrollment.html', {
        'selected_class': selected_class,
        'class_choices': class_choices,
        'show_class_selector': show_class_selector,
        'student_form': AddStudentForm(),
        'students': students,
        'return_url': return_url,
    })


@login_required
@is_teacher
def class_students(request, class_id):
    classe = get_object_or_404(Classe, id=class_id, main_teacher=request.user)
    students = classe.students.all().order_by('username')
    
    student_form = AddStudentForm()
    
    if request.method == 'POST' and 'add_student' in request.POST:
        student_form = AddStudentForm(request.POST)
        if student_form.is_valid():
            username = student_form.cleaned_data['username'].strip()
            User = get_user_model()
            
            existing_user = User.objects.filter(username=username).first()
            
            if existing_user:
                # Sécurité : On vérifie que ce n'est pas un membre du personnel
                if not can_enroll_as_student(existing_user):
                    messages.error(request, f"Erreur : '{username}' est un membre du personnel et ne peut pas être ajouté comme élève.")
                elif classe.students.filter(id=existing_user.id).exists():
                    messages.warning(request, f"L'élève {username} est déjà dans cette classe.")
                elif is_enrolled_in_another_class(classe, existing_user):
                    messages.error(
                        request,
                        f"L'élève {username} appartient déjà à une classe. "
                        "Il doit rejoindre celle-ci avec le code d'invitation.",
                    )
                else:
                    enroll_student(classe, existing_user)
                    messages.success(request, f"L'élève existant {username} a été ajouté à la classe.")
            else:
                # L'utilisateur n'existe pas, on le crée
                new_student = User.objects.create_user(
                    username=username,
                    first_name=student_form.cleaned_data.get('first_name', ''),
                    last_name=student_form.cleaned_data.get('last_name', '')
                )
                new_student.set_unusable_password()
                new_student.save()
                enroll_student(classe, new_student)
                messages.success(request, f"L'élève {username} a été créé et ajouté à la classe.")
                
            return redirect('class_students', class_id=classe.id)
                
    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes Classes', 'url': reverse('teacher_classes')},
        {'label': classe.name, 'url': reverse('class_detail', args=[classe.id])},
        {'label': 'Élèves', 'url': None}
    ]
    
    context = {
        'classe': classe,
        'students': students, # <-- Ruff sera content, la variable est utilisée ici
        'student_form': student_form,
        'class_tabs': class_tabs(request.user, classe, 'students'),
        'hide_class_form': True,
        'class_form': ClasseForm(),
        'breadcrumbs': breadcrumbs
    }
    return render(request, 'classroom/class_students.html', context)


@login_required
@is_teacher
def class_sequence_detail(request, class_id, sequence_id):
    classe = get_object_or_404(Classe, id=class_id, main_teacher=request.user)
    sequence = get_object_or_404(Sequence, id=sequence_id)
    
    if sequence not in classe.sequences.all():
        return redirect('class_detail', class_id=classe.id)
        
    # On crée les suivis manquants sans casser l'ordre existant
    for sess in sequence.sessions.all():
        SessionCompletion.objects.get_or_create(classe=classe, session=sess)

    # On récupère les séances triées
    completions = (
        SessionCompletion.objects
        .filter(classe=classe, session__in=sequence.sessions.all())
        .select_related('session')
        .order_by('order', 'id')
    )

    sessions = []
    for completion in completions:
        session = completion.session
        session.class_completion = completion
        sessions.append(session)
    
    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes Classes', 'url': reverse('teacher_classes')},
        {'label': classe.name, 'url': reverse('class_detail', args=[classe.id])},
        {'label': sequence.name, 'url': None}
    ]

    context = {
        'classe': classe,
        'sequence': sequence,
        'sessions': sessions,
        'is_sequence_locked': classe.locked_sequences.filter(
            pk=sequence.pk
        ).exists(),
        'breadcrumbs': breadcrumbs
    }
    return render(request, 'classroom/class_sequence_detail.html', context)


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


@login_required
@is_teacher
def import_students_csv(request, class_id):
    classe = get_object_or_404(Classe, id=class_id, main_teacher=request.user)
    
    if request.method == 'POST':
        form = ImportStudentsCSVForm(request.POST, request.FILES)
        if form.is_valid():
            csv_file = request.FILES['csv_file']
            
            try:
                is_excel = csv_file.name.lower().endswith(".xlsx")
                if is_excel:
                    reader = read_student_workbook(csv_file)
                else:
                    file_data = csv_file.read().decode("utf-8-sig").splitlines()
                    username_headers = {"username", "identifiant"}
                    headers = next(csv.reader(file_data), [])
                    delimiter = "," if username_headers.intersection(headers) else ";"
                    reader = csv.DictReader(file_data, delimiter=delimiter)

                    if not username_headers.intersection(reader.fieldnames or []):
                        messages.error(
                            request,
                            "Le fichier CSV doit contenir une colonne « username » ou « identifiant ».",
                        )
                        return redirect('class_detail', class_id=classe.id)

                User = get_user_model()
                added_count = 0
                error_count = 0
                errors = []
                
                for row_num, row in enumerate(reader, start=2): # Ligne 2 = première ligne de données
                    username = (row.get('username') or row.get('identifiant') or '').strip()

                    if not username and is_excel:
                        first_name = (row.get('first_name') or '').strip()
                        last_name = (row.get('last_name') or '').strip()
                        if not first_name or not last_name:
                            messages.warning(
                                request,
                                "Une ligne Excel sans identifiant doit contenir un prénom et un nom.",
                            )
                            continue

                        name = (first_name + last_name).lower()
                        name = name.replace('œ', 'oe').replace('æ', 'ae')
                        base = ''.join(
                            char for char in normalize('NFKD', name)
                            if char.isascii() and char.isalnum()
                        )
                        if not base:
                            messages.warning(request, "Impossible de générer un identifiant pour une ligne Excel.")
                            continue

                        if classe.students.filter(first_name=first_name, last_name=last_name).exists():
                            messages.warning(
                                request,
                                f"{first_name} {last_name} figure déjà dans cette classe. "
                                "Pour inscrire un homonyme, renseignez son identifiant.",
                            )
                            continue

                        with transaction.atomic():
                            for index in count(1):
                                suffix = '' if index == 1 else str(index)
                                candidate = base[:150 - len(suffix)] + suffix
                                student, created = User.objects.get_or_create(
                                    username=candidate,
                                    defaults={
                                        'first_name': first_name,
                                        'last_name': last_name,
                                        'password': make_password(None),
                                    },
                                )
                                if created:
                                    enroll_student(classe, student)
                                    added_count += 1
                                    break
                                if (
                                    student.first_name == first_name
                                    and student.last_name == last_name
                                    and classe.students.filter(pk=student.pk).exists()
                                ):
                                    break
                        continue

                    if not username:
                        continue
                    
                    existing_user = User.objects.filter(username=username).first()
                    
                    if existing_user:
                        # Sécurité : On bloque si c'est un membre du staff
                        if not can_enroll_as_student(existing_user):
                            error_count += 1
                            errors.append(f"Ligne {row_num} : '{username}' est un membre du personnel.")
                            continue

                        if classe.students.filter(id=existing_user.id).exists():
                            continue

                        if is_enrolled_in_another_class(classe, existing_user):
                            error_count += 1
                            errors.append(
                                f"Ligne {row_num} : '{username}' appartient déjà à une autre classe."
                            )
                            continue

                        enroll_student(classe, existing_user)
                        added_count += 1
                    else:
                        new_student = User.objects.create_user(
                            username=username,
                            first_name=row.get('first_name', ''),
                            last_name=row.get('last_name', '')
                        )
                        new_student.set_unusable_password()
                        new_student.save()
                        enroll_student(classe, new_student)
                        added_count += 1
                
                # Message de succès global
                messages.success(request, f"{added_count} élèves ont été ajoutés à la classe.")
                
                # Message d'alerte s'il y a eu des erreurs bloquantes
                if error_count > 0:
                    messages.warning(
                        request,
                        f"{error_count} lignes ont été ignorées "
                        "(compte du personnel ou élève déjà inscrit dans une autre classe).",
                    )
                    # Tu pourrais aussi afficher les détails dans une modale
                    
            except Exception as e:
                messages.error(request, f"Erreur technique lors de l'import : {str(e)}")
                
            return redirect('class_detail', class_id=classe.id)
    
    return redirect('class_detail', class_id=classe.id)
