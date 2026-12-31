import csv
from collections import defaultdict
from itertools import count

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import make_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.accounts.decorators import can_enroll_as_student, is_teacher
from apps.accounts.invitations import invite_student
from apps.learning.models import Result
from apps.pedagogy.models import Sequence

from ..enrollment import (
    enroll_student,
    find_student_by_email,
    is_enrolled_in_another_class,
    provision_student,
    student_username,
    unique_student_username,
)
from ..forms import AddStudentForm, ClasseForm, ImportStudentsCSVForm
from ..models import Classe, SessionCompletion
from ..student_import import read_student_workbook
from ..utils import (
    class_color,
    class_tabs,
    prepare_sequence_for_class,
)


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
            first_name = student_form.cleaned_data['first_name'].strip()
            last_name = student_form.cleaned_data['last_name'].strip()
            email = student_form.cleaned_data['email'].strip().lower()
            existing_user = find_student_by_email(email)
            if existing_user is not None:
                if not can_enroll_as_student(existing_user):
                    student_form.add_error(
                        'email',
                        "Cette adresse e-mail appartient déjà à un compte du personnel.",
                    )
                elif classe.students.filter(id=existing_user.id).exists():
                    messages.warning(
                        request,
                        f"L'élève {first_name} {last_name} est déjà dans cette classe.",
                    )
                elif is_enrolled_in_another_class(classe, existing_user):
                    messages.error(
                        request,
                        f"L'élève {first_name} {last_name} appartient déjà à une classe. "
                        "Il doit rejoindre celle-ci avec le code d'invitation.",
                    )
                else:
                    enroll_student(classe, existing_user)
                    if (
                        not existing_user.is_active
                        or not existing_user.has_usable_password()
                    ):
                        try:
                            invite_student(request, existing_user, email)
                        except ValidationError as error:
                            student_form.add_error(None, error.messages[0])
                        else:
                            messages.success(
                                request,
                                f"L'élève {first_name} {last_name} "
                                f"({existing_user.username}) a été ajouté à la classe. "
                                f"Une invitation a été envoyée à {email}.",
                            )
                    else:
                        messages.success(
                            request,
                            f"L'élève {first_name} {last_name} "
                            f"({existing_user.username}) a été ajouté à la classe.",
                        )
            else:
                username = unique_student_username(first_name, last_name)
                if not username:
                    student_form.add_error(
                        None,
                        "Impossible de générer un identifiant à partir du prénom et du nom.",
                    )
                else:
                    new_student = provision_student(
                        classe,
                        first_name,
                        last_name,
                        email,
                        username=username,
                    )
                    try:
                        invite_student(request, new_student, email)
                    except ValidationError as error:
                        student_form.add_error(None, error.messages[0])
                    else:
                        messages.success(
                            request,
                            f"L'élève {first_name} {last_name} ({username}) a été créé "
                            "et ajouté à la classe. "
                            f"Une invitation a été envoyée à {email}.",
                        )
            if not student_form.errors:
                return redirect('class_students', class_id=classe.id)

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes Classes', 'url': reverse('teacher_classes')},
        {'label': classe.name, 'url': reverse('class_detail', args=[classe.id])},
        {'label': 'Élèves', 'url': None}
    ]
    
    context = {
        'classe': classe,
        'students': students, # <-- Keeps Ruff happy, the variable is used here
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
        
    # Create missing tracking rows without breaking the existing order
    prepare_sequence_for_class(classe, sequence)

    # Fetch the sessions in order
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
                
                for row_num, row in enumerate(reader, start=2): # Line 2 = first data row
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

                        base = student_username(first_name, last_name)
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
                        # Safety check: block staff members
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
                
                # Global success message
                messages.success(request, f"{added_count} élèves ont été ajoutés à la classe.")
                
                # Message d'alerte s'il y a eu des erreurs bloquantes
                if error_count > 0:
                    messages.warning(
                        request,
                        f"{error_count} lignes ont été ignorées "
                        "(compte du personnel ou élève déjà inscrit dans une autre classe).",
                    )
                    # You could also show details in a modal
                    
            except Exception as e:
                messages.error(request, f"Erreur technique lors de l'import : {str(e)}")
                
            return redirect('class_detail', class_id=classe.id)
    
    return redirect('class_detail', class_id=classe.id)

