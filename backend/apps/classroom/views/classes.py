import csv
from collections import defaultdict

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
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


def _row_value(row, *names):
    """Return the first non-empty value among the given row keys."""
    for name in names:
        value = row.get(name)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""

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

    return render(request, 'classroom/student_enrollment.html', {
        'selected_class': selected_class,
        'class_choices': class_choices,
        'show_class_selector': show_class_selector,
        'student_form': AddStudentForm(),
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
                    needs_invitation = (
                        not existing_user.is_active
                        or not existing_user.has_usable_password()
                    )
                    try:
                        with transaction.atomic():
                            enroll_student(classe, existing_user)
                            if needs_invitation:
                                invite_student(request, existing_user, email)
                    except ValidationError as error:
                        student_form.add_error(None, error.messages[0])
                    else:
                        if needs_invitation:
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
                    try:
                        with transaction.atomic():
                            new_student = provision_student(
                                classe,
                                first_name,
                                last_name,
                                email,
                                username=username,
                            )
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

            if student_form.errors:
                return render(
                    request,
                    'classroom/student_enrollment.html',
                    {
                        'selected_class': classe,
                        'class_choices': [],
                        'show_class_selector': False,
                        'student_form': student_form,
                        'return_url': reverse('class_students', args=[classe.pk]),
                    },
                )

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

    if request.method != 'POST':
        return redirect('class_detail', class_id=classe.id)

    form = ImportStudentsCSVForm(request.POST, request.FILES)
    if not form.is_valid():
        return redirect('class_detail', class_id=classe.id)

    csv_file = request.FILES['csv_file']
    try:
        is_excel = csv_file.name.lower().endswith(".xlsx")
        if is_excel:
            rows = read_student_workbook(csv_file)
        else:
            file_data = csv_file.read().decode("utf-8-sig").splitlines()
            first_line = file_data[0] if file_data else ""
            delimiter = (
                ";"
                if ";" in first_line and "," not in first_line
                else ","
            )
            headers = next(csv.reader([first_line], delimiter=delimiter), [])
            normalized = {header.strip().casefold() for header in headers}
            username_headers = {"username", "identifiant"}
            email_headers = {"email", "e-mail", "mail", "courriel"}
            first_name_headers = {"first_name", "prénom", "prenom"}
            last_name_headers = {"last_name", "nom"}
            has_username = bool(username_headers & normalized)
            has_names = bool(
                (first_name_headers & normalized)
                and (last_name_headers & normalized)
            )
            has_email = bool(email_headers & normalized)
            if not has_username and not (has_names and has_email):
                messages.error(
                    request,
                    "Le fichier CSV doit contenir une colonne « username » ou "
                    "« identifiant », ou les colonnes prénom, nom et e-mail.",
                )
                return redirect('class_detail', class_id=classe.id)
            raw_rows = csv.DictReader(file_data, delimiter=delimiter)
            rows = [
                {
                    str(key).strip().casefold(): (value or "").strip()
                    for key, value in row.items()
                    if key is not None
                }
                for row in raw_rows
            ]

        User = get_user_model()
        added_count = 0
        error_count = 0
        errors = []

        for row_num, row in enumerate(rows, start=2):
            username = _row_value(row, "username", "identifiant")
            first_name = _row_value(row, "first_name", "prénom", "prenom")
            last_name = _row_value(row, "last_name", "nom")
            email = _row_value(
                row, "email", "e-mail", "mail", "courriel"
            ).lower()

            existing_user = None
            if username:
                existing_user = User.objects.filter(username=username).first()
            if existing_user is None and email:
                existing_user = find_student_by_email(email)

            if existing_user is not None:
                if not can_enroll_as_student(existing_user):
                    error_count += 1
                    errors.append(
                        f"Ligne {row_num} : ce compte est un membre du personnel."
                    )
                    continue
                if classe.students.filter(id=existing_user.id).exists():
                    continue
                if is_enrolled_in_another_class(classe, existing_user):
                    error_count += 1
                    errors.append(
                        f"Ligne {row_num} : « {username or email} » "
                        "appartient déjà à une autre classe."
                    )
                    continue
                needs_invitation = (
                    not existing_user.is_active
                    or not existing_user.has_usable_password()
                ) and (existing_user.email or email)
                try:
                    with transaction.atomic():
                        enroll_student(classe, existing_user)
                        if needs_invitation:
                            invite_student(
                                request,
                                existing_user,
                                existing_user.email or email,
                            )
                except ValidationError:
                    error_count += 1
                    errors.append(
                        f"Ligne {row_num} : l’invitation n’a pas pu être envoyée."
                    )
                else:
                    added_count += 1
                continue
            if not first_name or not last_name:
                error_count += 1
                errors.append(
                    f"Ligne {row_num} : le prénom et le nom sont obligatoires."
                )
                continue
            if not email:
                error_count += 1
                errors.append(
                    f"Ligne {row_num} : l’adresse e-mail est obligatoire."
                )
                continue
            try:
                validate_email(email)
            except ValidationError:
                error_count += 1
                errors.append(
                    f"Ligne {row_num} : l’adresse e-mail n’est pas valide."
                )
                continue
            if classe.students.filter(email__iexact=email).exists():
                continue

            if username and not User.objects.filter(username=username).exists():
                chosen_username = username
            else:
                chosen_username = unique_student_username(first_name, last_name)
            if not chosen_username:
                error_count += 1
                errors.append(
                    f"Ligne {row_num} : impossible de générer un identifiant."
                )
                continue

            try:
                with transaction.atomic():
                    student = provision_student(
                        classe,
                        first_name,
                        last_name,
                        email,
                        username=chosen_username,
                    )
                    invite_student(request, student, email)
            except ValidationError:
                error_count += 1
                errors.append(
                    f"Ligne {row_num} : l’invitation n’a pas pu être envoyée."
                )
            else:
                added_count += 1

        messages.success(
            request,
            f"{added_count} élèves ont été ajoutés à la classe.",
        )
        if error_count > 0:
            messages.warning(
                request,
                f"{error_count} lignes ont été ignorées.",
            )
            for error in errors:
                messages.warning(request, error)
    except ValueError as error:
        messages.error(request, str(error))
    except Exception as error:
        messages.error(
            request,
            f"Erreur technique lors de l'import : {error}",
        )

    return redirect('class_detail', class_id=classe.id)