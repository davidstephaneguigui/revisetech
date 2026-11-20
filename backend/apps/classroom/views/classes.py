import csv

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.accounts.decorators import is_teacher
from apps.pedagogy.models import Sequence

from ..forms import AddStudentForm, ImportStudentsCSVForm
from ..models import Classe, SessionCompletion
from ..utils import get_student_global_score


@login_required
@is_teacher
def teacher_results(request):
    classes = Classe.objects.filter(main_teacher=request.user).order_by('name')
    
    # Préparation du fil d'Ariane
    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes Classes', 'url': None} # Dernier élément, non cliquable
    ]
    
    context = {
        'classes': classes,
        'breadcrumbs': breadcrumbs
    }
    return render(request, 'classroom/teacher_results.html', context)


@login_required
@is_teacher
def class_detail(request, class_id, *, manage_sequences=False):
    """Show the class dashboard or its sequence management page."""
    classe = get_object_or_404(Classe, id=class_id, main_teacher=request.user)
    page_name = 'class_sequences' if manage_sequences else 'class_detail'

    if request.method == 'POST':
        if 'add_sequences' in request.POST:
            sequence_ids = request.POST.getlist('sequences')
            if sequence_ids:
                sequences = Sequence.objects.filter(
                    id__in=sequence_ids,
                    status='PUBLISHED',
                )
                for sequence in sequences:
                    classe.sequences.add(sequence)
                messages.success(
                    request,
                    f"{sequences.count()} séquence(s) ajoutée(s) à la classe.",
                )
            else:
                messages.error(request, "Aucune séquence sélectionnée.")

        return redirect(page_name, class_id=classe.id)

    assigned_sequences = classe.sequences.select_related('chapter').order_by(
        'chapter__name', 'chapter_id', 'name', 'id'
    )
    available_sequences = Sequence.objects.filter(status='PUBLISHED').exclude(
        id__in=classe.sequences.all()
    )

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes Classes', 'url': reverse('teacher_results')},
        {'label': classe.name, 'url': None},
    ]

    template_name = 'classroom/class_hub.html'
    if manage_sequences:
        template_name = 'classroom/class_sequences.html'
        breadcrumbs[-1]['url'] = reverse('class_detail', args=[classe.id])
        breadcrumbs.append({'label': 'Séquences', 'url': None})

    context = {
        'classe': classe,
        'assigned_sequences': assigned_sequences,
        'available_sequences': available_sequences,
        'breadcrumbs': breadcrumbs,
    }
    return render(request, template_name, context)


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
                if existing_user.is_staff or existing_user.is_superuser or existing_user.groups.filter(name__in=['Enseignant', 'Régulateur', 'Concepteur']).exists():
                    messages.error(request, f"Erreur : '{username}' est un membre du personnel et ne peut pas être ajouté comme élève.")
                elif classe.students.filter(id=existing_user.id).exists():
                    messages.warning(request, f"L'élève {username} est déjà dans cette classe.")
                else:
                    classe.students.add(existing_user)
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
                classe.students.add(new_student)
                messages.success(request, f"L'élève {username} a été créé et ajouté à la classe.")
                
            return redirect('class_students', class_id=classe.id)
                
    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes Classes', 'url': reverse('teacher_results')},
        {'label': classe.name, 'url': reverse('class_detail', args=[classe.id])},
        {'label': 'Élèves', 'url': None}
    ]
    
    context = {
        'classe': classe,
        'students': students, # <-- Ruff sera content, la variable est utilisée ici
        'student_form': student_form,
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
        {'label': 'Mes Classes', 'url': reverse('teacher_results')},
        {'label': classe.name, 'url': reverse('class_detail', args=[classe.id])},
        {'label': sequence.name, 'url': None}
    ]

    context = {
        'classe': classe,
        'sequence': sequence,
        'sessions': sessions,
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
    
    # On prépare les données pour le template
    student_data = []
    for student in students:
        score, color = get_student_global_score(student)
        student_data.append({
            'student': student,
            'score': score,
            'color': color
        })
        

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Mes Classes', 'url': reverse('teacher_results')},
        {'label': classe.name, 'url': reverse('class_detail', args=[classe.id])}, # <-- ICI
        {'label': 'Résultats', 'url': None}
    ]
    
    context = {
        'classe': classe,
        'student_data': student_data,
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
                file_data = csv_file.read().decode("utf-8").splitlines()
                reader = csv.DictReader(file_data)
                
                User = get_user_model()
                added_count = 0
                error_count = 0
                errors = []
                
                for row_num, row in enumerate(reader, start=2): # Ligne 2 = première ligne de données
                    username = row.get('username') or row.get('identifiant')
                    if not username:
                        continue
                    username = username.strip()
                    
                    existing_user = User.objects.filter(username=username).first()
                    
                    if existing_user:
                        # Sécurité : On bloque si c'est un membre du staff
                        if existing_user.is_staff or existing_user.is_superuser:
                            error_count += 1
                            errors.append(f"Ligne {row_num} : '{username}' est un membre du personnel.")
                            continue
                        
                        if not classe.students.filter(id=existing_user.id).exists():
                            classe.students.add(existing_user)
                            added_count += 1
                    else:
                        new_student = User.objects.create_user(
                            username=username,
                            first_name=row.get('first_name', ''),
                            last_name=row.get('last_name', '')
                        )
                        new_student.set_unusable_password()
                        new_student.save()
                        classe.students.add(new_student)
                        added_count += 1
                
                # Message de succès global
                messages.success(request, f"{added_count} élèves ont été ajoutés à la classe.")
                
                # Message d'alerte s'il y a eu des erreurs bloquantes
                if error_count > 0:
                    messages.warning(request, f"{error_count} lignes ont été ignorées (identifiants réservés au personnel).")
                    # Tu pourrais aussi afficher les détails dans une modale
                    
            except Exception as e:
                messages.error(request, f"Erreur technique lors de l'import : {str(e)}")
                
            return redirect('class_detail', class_id=classe.id)
    
    return redirect('class_detail', class_id=classe.id)
