from django.db.models import Exists, OuterRef, Q
from django.urls import reverse

from apps.accounts.decorators import get_user_roles
from apps.classroom.models import ActivitySelection, Classe, SessionCompletion, Suggestion
from apps.learning.models import Badge, Result, StudentSequencePlan
from apps.learning.scoring import progress_band, sequence_progress, summarize_sequences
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


def progress_color(percent):
    """Colour for a progress percentage (0 to 100)."""
    return progress_band((percent or 0) / 100)["color"]


def _validated_student_sequences(student):
    return Sequence.objects.filter(
        classes__students=student,
        status="VALIDATED",
    ).distinct()


def get_student_global_progress(student):
    """Return the student's visible points, credits and progress."""
    return summarize_sequences(student, _validated_student_sequences(student))


def get_student_progress(student):
    """Return the headline figures of a student: sequences, progress and badges."""
    visible_sequences = list(_validated_student_sequences(student))
    summary = summarize_sequences(student, visible_sequences)
    result_sequence_ids = set(
        Result.objects.filter(student=student)
        .values_list("activity__sessions__sequence_id", flat=True)
    )
    badges = list(
        Badge.objects
        .filter(student=student)
        .select_related('sequence')
        .order_by('-date_obtained')
    )
    return {
        'sequences_done': sum(
            1
            for sequence in visible_sequences
            if sequence.pk in result_sequence_ids
        ),
        'sequences_total': len(visible_sequences),
        'percent': summary['percent'],
        'points_earned': summary['points_earned'],
        'points_total': summary['points_total'],
        'credits_earned': summary['credits_earned'],
        'credits_total': summary['credits_total'],
        'color': summary['color'],
        'band': summary['band'],
        'has_results': summary['has_results'],
        'badges': len(badges),
        'last_badge': badges[0].sequence.name if badges else None,
    }


def compute_sequence_stats(sequence, classe=None):
    """Compute the average, min, max progress and headcount of a sequence."""
    results = Result.objects.filter(activity__sessions__sequence=sequence)
    if classe:
        results = results.filter(student__student_classes=classe).distinct()

    students = {}
    for result in results.select_related("student"):
        students[result.student_id] = result.student

    percents = []
    for student in students.values():
        progress = sequence_progress(student, sequence)
        if progress["has_results"]:
            percents.append(progress["percent"])

    if not percents:
        return None, None, None, 0

    return (
        round(sum(percents) / len(percents), 1),
        min(percents),
        max(percents),
        len(percents),
    )


def get_assignable_sequences(teacher):
    """Return sequences this teacher can assign to a class."""
    return Sequence.objects.filter(
        Q(status="VALIDATED", needs_second_review=False)
        | Q(status="SUBMITTED", creator=teacher)
    )


def prepare_sequence_for_class(classe, sequence):
    """Create missing tracking and activity selections for an assigned sequence."""
    for session in sequence.sessions.all():
        SessionCompletion.objects.get_or_create(classe=classe, session=session)
    activities = Activity.objects.filter(
        sessions__sequence=sequence,
        is_local=False,
    ).distinct()
    for activity in activities:
        ActivitySelection.objects.get_or_create(
            classe=classe,
            activity=activity,
        )


def can_student_access_sequence(student, sequence):
    """Check whether a student can access a sequence."""
    assigned_classes = student.student_classes.filter(sequences=sequence)
    if not assigned_classes.exists():
        return False
    if sequence.status == "VALIDATED":
        return True
    if sequence.status == "SUBMITTED":
        return assigned_classes.filter(main_teacher_id=sequence.creator_id).exists()
    return False


def get_sequences_available_to_student(student):
    """Return every sequence the student can access."""
    assigned_classes = student.student_classes.filter(sequences=OuterRef("pk"))
    classes_taught_by_creator = assigned_classes.filter(main_teacher_id=OuterRef("creator_id"))

    return Sequence.objects.filter(
        (Q(status="VALIDATED") & Exists(assigned_classes))
        | (Q(status="SUBMITTED") & Exists(classes_taught_by_creator))
    ).distinct()


def can_view_activity_content(user, activity):
    """Return whether an account may open an activity outside student rules.

    Global activities are visible to the staff roles that can view unpublished
    content. A local activity belongs to one class: only its author, the class
    main teacher, regulators and administrators may read it.
    """
    if not user or not user.is_authenticated:
        return False
    roles = get_user_roles(user)
    if user.is_staff or user.is_superuser or "Administrateur" in roles:
        return True
    if activity.is_local:
        if "Régulateur" in roles:
            return True
        if activity.creator_id == user.pk:
            return True
        return bool(
            activity.classe_id
            and activity.classe.main_teacher_id == user.pk
        )
    return bool(
        roles & {"Enseignant", "Concepteur", "Régulateur", "Administrateur"}
    )


def can_student_access_activity(student, activity):
    """Check whether a student can access an activity:
    - The activity must be selected (is_used=True) or local to the class.
    - The sequence must be accessible.
    - The session must be included (is_included=True) for one of the student's classes.
    """
    student_classes = student.student_classes.all()

    # 1. Check that the activity is available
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

    # 2. Check that the activity is in an included session and an accessible sequence
    for session in activity.sessions.all():
        sequence = session.sequence
        if not can_student_access_sequence(student, sequence):
            continue
        # A submitted sequence is a preview: nothing in it is validated yet.
        if sequence.status != "SUBMITTED":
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
    """Activities the student can open in this sequence."""
    student_classes = sequence.classes.filter(students=student)
    submitted = sequence.status == "SUBMITTED"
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
    """Every activity the student can open, across all sequences."""
    activity_ids = set()
    for sequence in get_sequences_available_to_student(student):
        activity_ids.update(
            student_sequence_activities(student, sequence).values_list("pk", flat=True)
        )
    return Activity.objects.filter(pk__in=activity_ids)


def get_suggestable_sequences(student):
    """Sequences a suggestion may target.

    Assigned to one of the student's classes, validated and still in the programme:
    a postponed sequence no longer receives suggestions.
    """
    postponed = StudentSequencePlan.objects.filter(
        student=student, is_postponed=True
    ).values("sequence_id")
    return (
        get_sequences_available_to_student(student)
        .filter(status="VALIDATED")
        .exclude(pk__in=postponed)
    )


def get_suggestable_activities(student):
    """Activities a teacher can suggest to this student."""
    activity_ids = set()
    for sequence in get_suggestable_sequences(student):
        activity_ids.update(
            student_sequence_activities(student, sequence).values_list(
                "pk", flat=True
            )
        )
    return Activity.objects.filter(pk__in=activity_ids)


def get_suggestable_sessions(student):
    """Sessions a teacher can suggest to this student.

    Those from suggestable sequences, validated and included for one of the student's classes.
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
    """Suggestions a student sees: their own and those of their classes."""
    return Suggestion.objects.filter(
        Q(student=student) | Q(classe__in=student.student_classes.all())
    )


def get_class_sequence_scores(classe, sequences):
    """Percentage progress per student and per sequence for a class."""
    sequences = list(sequences)
    scores = {}
    for student in classe.students.all():
        for sequence in sequences:
            has_result = Result.objects.filter(
                student=student,
                activity__sessions__sequence=sequence,
            ).exists()
            if not has_result:
                continue
            progress = sequence_progress(student, sequence)
            scores.setdefault(student.id, {})[sequence.id] = progress["percent"]
    return scores


def get_class_suggestable_sessions(classe):
    """Sessions a teacher can suggest to a whole class.

    Sequences assigned to the class and validated, sessions validated and included for the class.
    """
    return (
        Session.objects.filter(
            sequence__in=classe.sequences.filter(status="VALIDATED"),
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