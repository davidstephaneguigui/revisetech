from django.db.models import Exists, OuterRef, Q
from django.urls import reverse

from apps.classroom.models import ActivitySelection, Classe, SessionCompletion, Suggestion
from apps.learning.models import Badge, Result, StudentSequencePlan
from apps.pedagogy.models import Activity, Sequence, Session, SessionActivity

CLASS_TAB_SECTIONS = {
    'hub': ('teacher:classes', 'class_detail'),
    'sequences': ('teacher:sequences', 'class_sequences'),
    'students': ('student_directory', 'class_students'),
    'results': ('teacher:results', 'class_results'),
}


def class_tabs(user, classe=None, section='hub'):
    """Return the class tab bar: Toutes plus one tab per class of the teacher."""
    global_name, class_name = CLASS_TAB_SECTIONS.get(
        section, CLASS_TAB_SECTIONS['hub']
    )
    tabs = [{
        'label': 'Tous' if section == 'students' else 'Toutes',
        'url': reverse(global_name),
        'active': classe is None,
    }]
    for item in Classe.objects.filter(main_teacher=user).order_by('name'):
        tabs.append({
            'label': item.name,
            'url': reverse(class_name, args=[item.id]),
            'active': classe is not None and item.id == classe.id,
        })
    return tabs


def prepare_session_url(classe, session, origin=""):
    """Return the prepare page URL, keeping its origin when one is given."""
    url = reverse('prepare_session', args=[classe.id, session.id])
    if origin:
        return f'{url}?depuis={origin}'
    return url


CLASS_COLORS = (
    '#6a1b9a', '#1976d2', '#00897b', '#ef6c00', '#c2185b', '#5e35b1',
)


def class_color(classe):
    """Return a stable colour for a class badge."""
    return CLASS_COLORS[classe.id % len(CLASS_COLORS)]


def score_color(score_20):
    """Couleur d'un score sur 20, partagée par l'élève et sa classe."""
    if score_20 >= 15:
        return "#198754" # Vert
    if score_20 >= 10:
        return "#ffc107" # Jaune
    if score_20 >= 5:
        return "#fd7e14" # Orange
    return "#dc3545" # Rouge


def get_student_global_score(student):
    """
    Calcule le score global d'un élève (Option B : total des points / total possible).
    Retourne un tuple (score_sur_20, couleur_hex).
    """
    results = Result.objects.filter(student=student)
    
    total_obtained = 0
    total_possible = 0
    
    for r in results:
        if r.activity:
            total_obtained += r.score
            # On compte le maximum enregistré avec la tentative
            total_possible += r.max_score
            
    if total_possible == 0:
        return None, "secondary" # Gris (pas de note)
        
    percentage = (total_obtained / total_possible) * 100
    score_20 = (percentage * 20) / 100
    
    return round(score_20, 1), score_color(score_20)


def get_student_progress(student):
    """Return the headline figures of a student: sequences, average and badges."""
    results = (
        Result.objects
        .filter(student=student)
        .select_related('activity')
        .prefetch_related('activity__sessions__sequence')
    )
    sequences = {}
    for result in results:
        for session in result.activity.sessions.all():
            sequences[session.sequence_id] = session.sequence

    average, color = get_student_global_score(student)
    badges = list(
        Badge.objects
        .filter(student=student)
        .select_related('sequence')
        .order_by('-date_obtained')
    )
    return {
        'sequences_done': len(sequences),
        'sequences_total': (
            Sequence.objects
            .filter(classes__students=student, status='VALIDEE')
            .distinct()
            .count()
        ),
        'average': average,
        'color': color,
        'badges': len(badges),
        'last_badge': badges[0].sequence.name if badges else None,
    }


def compute_sequence_stats(sequence, classe=None):
    """
    Calcule les stats (moyenne, min, max, nb_élèves) pour une séquence donnée.
    Si une classe est fournie, filtre sur cette classe.
    """
    # 1. On récupère toutes les activités de la séquence
    activities = []
    for session in sequence.sessions.all():
        for activity in session.activities.all():
            activities.append(activity)

    # 2. On récupère les résultats pour ces activités
    results = Result.objects.filter(activity__in=activities)
    if classe:
        results = results.filter(student__student_classes=classe).distinct()

    # 3. On regroupe par élève pour calculer leur score global sur la séquence
    student_scores = {}
    for res in results:
        if res.student_id not in student_scores:
            student_scores[res.student_id] = {'obtained': 0, 'total': 0}
        student_scores[res.student_id]['obtained'] += res.score
        student_scores[res.student_id]['total'] += res.max_score

    # 4. On calcule les notes sur 20
    scores_sur_20 = []
    for s_id, data in student_scores.items():
        if data['total'] > 0:
            score = (data['obtained'] / data['total']) * 20
            scores_sur_20.append(score)

    if not scores_sur_20:
        return None, None, None, 0

    # 5. On retourne moyenne, min, max, effectif
    return (sum(scores_sur_20) / len(scores_sur_20)), min(scores_sur_20), max(scores_sur_20), len(scores_sur_20)


def get_assignable_sequences(teacher):
    """Return sequences this teacher can assign to a class."""
    return Sequence.objects.filter(
        Q(status="VALIDEE", needs_second_review=False)
        | Q(status="SOUMISE", creator=teacher)
    )


def can_student_access_sequence(student, sequence):
    """
    Vérifie si un élève peut accéder à une séquence.
    """
    assigned_classes = student.student_classes.filter(sequences=sequence)
    if not assigned_classes.exists():
        return False
    if sequence.status == "VALIDEE":
        return True
    if sequence.status == "SOUMISE":
        return assigned_classes.filter(main_teacher_id=sequence.creator_id).exists()
    return False


def get_sequences_available_to_student(student):
    """Retourne toutes les séquences accessibles par l'élève."""
    assigned_classes = student.student_classes.filter(sequences=OuterRef("pk"))
    classes_taught_by_creator = assigned_classes.filter(main_teacher_id=OuterRef("creator_id"))

    return Sequence.objects.filter(
        (Q(status="VALIDEE") & Exists(assigned_classes))
        | (Q(status="SOUMISE") & Exists(classes_taught_by_creator))
    ).distinct()


def can_student_access_activity(student, activity):
    """
    Vérifie si un élève peut accéder à une activité :
    - L'activité doit être sélectionnée (is_used=True) ou locale à la classe.
    - La séquence doit être accessible.
    - La séance doit être incluse (is_included=True) pour une classe de l'élève.
    """
    student_classes = student.student_classes.all()

    # 1. Vérifier que l'activité est disponible
    if activity.is_local:
        if not student_classes.filter(pk=activity.classe_id).exists():
            return False
    else:
        if not ActivitySelection.objects.filter(
            classe__in=student_classes,
            activity=activity,
            is_used=True
        ).exists():
            return False

    # 2. Vérifier que l'activité est dans une séance incluse et une séquence accessible
    for session in activity.sessions.all():
        sequence = session.sequence
        if not can_student_access_sequence(student, sequence):
            continue
        # Une séquence soumise est une prévisualisation : rien n'y est encore validé.
        if sequence.status != "SOUMISE":
            if not session.is_validated:
                continue
            if not SessionActivity.objects.filter(
                session=session,
                activity=activity,
                is_validated=True,
            ).exists():
                continue
        if not SessionCompletion.objects.filter(
            classe__in=student_classes,
            session=session,
            is_included=True
        ).exists():
            continue
        return True

    return False


def student_sequence_activities(student, sequence):
    """Les activités que l'élève peut ouvrir dans cette séquence."""
    student_classes = sequence.classes.filter(students=student)
    submitted = sequence.status == "SOUMISE"
    if submitted:
        student_classes = student_classes.filter(main_teacher_id=sequence.creator_id)

    filters = {
        "session_activities__session__sequence": sequence,
        "session_activities__session__completions__classe__in": student_classes,
        "session_activities__session__completions__is_included": True,
    }
    if not submitted:
        filters["session_activities__session__is_validated"] = True
        filters["session_activities__is_validated"] = True

    return (
        Activity.objects.filter(**filters)
        .filter(
            Q(is_local=True, classe__in=student_classes)
            | Q(
                is_local=False,
                selections__classe__in=student_classes,
                selections__is_used=True,
            )
        )
        .distinct()
    )


def get_activities_available_to_student(student):
    """Toutes les activités que l'élève peut ouvrir, toutes séquences confondues."""
    activity_ids = set()
    for sequence in get_sequences_available_to_student(student):
        activity_ids.update(
            student_sequence_activities(student, sequence).values_list("pk", flat=True)
        )
    return Activity.objects.filter(pk__in=activity_ids)


def get_suggestable_sequences(student):
    """Les séquences qu'une suggestion peut viser.

    Attribuées à une classe de l'élève, validées et encore au programme :
    une séquence mise en attente ne reçoit plus de suggestion.
    """
    postponed = StudentSequencePlan.objects.filter(
        student=student, is_postponed=True
    ).values("sequence_id")
    return (
        get_sequences_available_to_student(student)
        .filter(status="VALIDEE")
        .exclude(pk__in=postponed)
    )


def get_suggestable_activities(student):
    """Les activités qu'un enseignant peut suggérer à cet élève."""
    activity_ids = set()
    for sequence in get_suggestable_sequences(student):
        activity_ids.update(
            student_sequence_activities(student, sequence).values_list(
                "pk", flat=True
            )
        )
    return Activity.objects.filter(pk__in=activity_ids)


def get_suggestable_sessions(student):
    """Les séances qu'un enseignant peut suggérer à cet élève.

    Celles des séquences suggérables, validées et retenues pour une classe
    de l'élève.
    """
    return (
        Session.objects.filter(
            sequence__in=get_suggestable_sequences(student),
            is_validated=True,
            completions__classe__in=student.student_classes.all(),
            completions__is_included=True,
        )
        .select_related("sequence")
        .distinct()
    )


def suggestions_visible_to(student):
    """Les suggestions qu'un élève voit : les siennes et celles de ses classes."""
    return Suggestion.objects.filter(
        Q(student=student) | Q(classe__in=student.student_classes.all())
    )


def get_class_sequence_scores(classe, sequences):
    """Score sur 20 par élève et par séquence pour une classe.

    Retourne un dictionnaire {student_id: {sequence_id: score}}, sans entrée
    pour les élèves qui n'ont aucun résultat.
    """
    sequence_ids = [sequence.id for sequence in sequences]
    rows = (
        Result.objects.filter(
            student__student_classes=classe,
            activity__sessions__sequence_id__in=sequence_ids,
        )
        .values(
            "student_id",
            "activity__sessions__sequence_id",
            "id",
            "score",
            "max_score",
        )
        .distinct()
    )

    totals = {}
    for row in rows:
        key = (row["student_id"], row["activity__sessions__sequence_id"])
        obtained, total = totals.get(key, (0, 0))
        totals[key] = (obtained + row["score"], total + row["max_score"])

    scores = {}
    for (student_id, sequence_id), (obtained, total) in totals.items():
        if total <= 0:
            continue
        scores.setdefault(student_id, {})[sequence_id] = round(
            (obtained / total) * 20, 1
        )
    return scores


def get_class_suggestable_sessions(classe):
    """Les séances qu'un enseignant peut suggérer à une classe entière.

    Séquences affectées à la classe et validées, séances validées et retenues
    pour la classe.
    """
    return (
        Session.objects.filter(
            sequence__in=classe.sequences.filter(status="VALIDEE"),
            is_validated=True,
            completions__classe=classe,
            completions__is_included=True,
        )
        .select_related("sequence")
        .distinct()
    )

def get_class_suggestable_activities(classe):
    """Return the validated activities a teacher may suggest to a class."""
    return (
        Activity.objects.filter(
            session_activities__session__in=get_class_suggestable_sessions(classe),
            session_activities__is_validated=True,
        )
        .filter(
            Q(is_local=True, classe=classe)
            | Q(
                is_local=False,
                selections__classe=classe,
                selections__is_used=True,
            )
        )
        .distinct()
        .order_by("title", "pk")
    )

def suggest_to_students(
    classe,
    teacher,
    students,
    *,
    activity=None,
    session=None,
    message="",
):
    """Create a suggestion for selected students or the whole class."""
    students = list(students)
    if students and len(students) == classe.students.count():
        Suggestion.objects.create(
            teacher=teacher,
            classe=classe,
            activity=activity,
            session=session,
            message=message,
        )
        return 1

    for student in students:
        Suggestion.objects.create(
            teacher=teacher,
            student=student,
            activity=activity,
            session=session,
            message=message,
        )
    return len(students)


def suggest_session_to_students(classe, teacher, session, students, message=""):
    """Create a session suggestion for selected students or the whole class."""
    return suggest_to_students(
        classe,
        teacher,
        students,
        session=session,
        message=message,
    )