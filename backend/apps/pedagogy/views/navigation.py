from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.accounts.decorators import get_user_roles, is_designer
from apps.classroom.utils import can_student_access_activity
from apps.learning.models import Badge, Result

from ..models import Activity, Chapter, Choice, Matiere, Sequence, Session
from .activities import can_view_unpublished


def _catalogue_context(prefix, label):
    """Routes et libellé du catalogue pour un espace donné."""
    return {
        "index": f"{prefix}_index",
        "subject": f"{prefix}_subject",
        "chapter": f"{prefix}_chapter",
        "sequence": f"{prefix}_sequence",
        "session": f"{prefix}_session",
        "label": label,
    }


DESIGNER_CATALOGUE = _catalogue_context("catalogue", "Mes contenus")
TEACHER_CATALOGUE = _catalogue_context("teacher_catalogue", "Bibliothèque de séquences")


def _class_query(request):
    """Chaîne de requête qui garde la classe choisie à travers les niveaux."""
    class_id = request.GET.get("classe", "")
    return f"?classe={class_id}" if class_id.isdigit() else ""


def _content_trail(subject, chapter=None, sequence=None, session=None, catalogue=DESIGNER_CATALOGUE):
    """Fil d'Ariane des contenus, construit depuis la donnée."""
    trail = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
        {"label": catalogue["label"], "url": reverse(catalogue["index"])},
        {"label": subject.name, "url": reverse(catalogue["subject"], args=[subject.id])},
    ]
    if chapter is None:
        trail[-1]["url"] = None
        return trail

    trail.append({
        "label": chapter.name,
        "url": reverse(catalogue["chapter"], args=[subject.id, chapter.id]),
    })
    if sequence is None:
        trail[-1]["url"] = None
        return trail

    trail.append({
        "label": sequence.name,
        "url": reverse(
            catalogue["sequence"],
            args=[subject.id, chapter.id, sequence.id],
        ),
    })
    if session is None:
        trail[-1]["url"] = None
        return trail

    trail.append({
        "label": session.name,
        "url": reverse(
            catalogue["session"],
            args=[subject.id, chapter.id, sequence.id, session.id],
        ),
    })
    trail[-1]["url"] = None
    return trail


def _contents_index(request, sequence_scope=None, catalogue=DESIGNER_CATALOGUE):
    """Liste les matières qui portent du contenu."""
    subjects = Matiere.objects.filter(chapters__isnull=False)
    if sequence_scope is not None:
        subjects = subjects.filter(chapters__sequences__in=sequence_scope)
    subjects = subjects.distinct().order_by("name")

    breadcrumbs = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
        {"label": catalogue["label"], "url": None},
    ]
    return render(
        request,
        "pedagogy/contents_index.html",
        {
            "subjects": subjects,
            "breadcrumbs": breadcrumbs,
            "catalogue": catalogue,
            "class_query": _class_query(request),
        },
    )


def _subject_detail(request, subject_id, sequence_scope=None, catalogue=DESIGNER_CATALOGUE):
    """
    Display the chapters (modules) of a specific subject.
    """
    subject = get_object_or_404(Matiere, id=subject_id)
    chapters = subject.chapters.all()
    if sequence_scope is not None:
        chapters = chapters.filter(sequences__in=sequence_scope).distinct()

    context = {
        'subject': subject,
        'chapters': chapters,
        'breadcrumbs': _content_trail(subject, catalogue=catalogue),
        'catalogue': catalogue,
        'class_query': _class_query(request),
    }

    return render(request, 'pedagogy/subject_detail.html', context)


def _chapter_detail(request, subject_id, chapter_id, sequence_scope=None, catalogue=DESIGNER_CATALOGUE):
    """
    Display the sequences of a specific chapter.

    The URL carries the subject: a chapter asked under another subject
    gives a 404.
    """
    chapter = get_object_or_404(Chapter, id=chapter_id, matiere_id=subject_id)
    sequences = chapter.sequences.all()
    if sequence_scope is not None:
        sequences = sequences.filter(pk__in=sequence_scope)

    context = {
        'chapter': chapter,
        'sequences': sequences,
        'breadcrumbs': _content_trail(chapter.matiere, chapter, catalogue=catalogue),
        'catalogue': catalogue,
        'class_query': _class_query(request),
    }

    return render(request, 'pedagogy/chapter_detail.html', context)


def _sequence_detail(request, subject_id, chapter_id, sequence_id, sequence_scope=None, catalogue=DESIGNER_CATALOGUE, extra_context=None):
    """
    Display the sessions of a specific sequence.

    The URL carries the subject and the chapter: a mismatch gives a 404.
    """
    sequences = Sequence.objects.all()
    if sequence_scope is not None:
        sequences = sequences.filter(pk__in=sequence_scope)
    sequence = get_object_or_404(
        sequences,
        id=sequence_id,
        chapter_id=chapter_id,
        chapter__matiere_id=subject_id,
    )
    sessions = sequence.sessions.all()

    context = {
        'sequence': sequence,
        'sessions': sessions,
        'breadcrumbs': _content_trail(
            sequence.chapter.matiere,
            sequence.chapter,
            sequence,
            catalogue=catalogue,
        ),
        'catalogue': catalogue,
    }
    if extra_context:
        context.update(extra_context)

    return render(request, 'pedagogy/sequence_detail.html', context)


def _session_detail(request, subject_id, chapter_id, sequence_id, session_id, sequence_scope=None, catalogue=DESIGNER_CATALOGUE):
    """
    Display the activities of a specific session.

    The URL carries subject, chapter and sequence: a mismatch gives a 404.
    """
    sessions = Session.objects.all()
    if sequence_scope is not None:
        sessions = sessions.filter(sequence__in=sequence_scope)
    session = get_object_or_404(
        sessions,
        id=session_id,
        sequence_id=sequence_id,
        sequence__chapter_id=chapter_id,
        sequence__chapter__matiere_id=subject_id,
    )
    activities = session.activities.all()

    context = {
        'session': session,
        'activities': activities,
        'breadcrumbs': _content_trail(
            session.sequence.chapter.matiere,
            session.sequence.chapter,
            session.sequence,
            session,
            catalogue=catalogue,
        ),
        'catalogue': catalogue,
    }

    return render(request, 'pedagogy/session_detail.html', context)


@is_designer
def contents_index(request):
    return _contents_index(request)


@is_designer
def subject_detail(request, subject_id):
    return _subject_detail(request, subject_id)


@is_designer
def chapter_detail(request, subject_id, chapter_id):
    return _chapter_detail(request, subject_id, chapter_id)


@is_designer
def sequence_detail(request, subject_id, chapter_id, sequence_id):
    return _sequence_detail(request, subject_id, chapter_id, sequence_id)


@is_designer
def session_detail(request, subject_id, chapter_id, sequence_id, session_id):
    return _session_detail(request, subject_id, chapter_id, sequence_id, session_id)


@login_required
def activity_detail(request, activity_id):
    """
    Display the content of a specific activity and handle quiz submission.
    """
    activity = get_object_or_404(Activity, id=activity_id)
    
    if not can_view_unpublished(request.user) and not can_student_access_activity(request.user, activity):
        raise Http404("Vous n’avez pas accès à cette activité.")
            
    questions = None
    score = None
    quiz_data = [] # <-- NOUVEAU : Préparation des données pour React
    
    if activity.activity_type == 'QUIZ':
        questions = activity.questions.prefetch_related('choices').all()
        
        # --- NOUVEAU : On construit la liste pour React ---
        for q in questions:
            quiz_data.append({
                'id': q.id,
                'text': q.text,
                'choices': [{'id': c.id, 'text': c.text} for c in q.choices.all()]
            })
        
        # L'ancienne logique POST (conservée au cas où)
        if request.method == 'POST':
            score = 0
            for question in questions:
                choice_id = request.POST.get(f'question_{question.id}')
                if choice_id:
                    try:
                        selected_choice = question.choices.get(id=choice_id)
                        if selected_choice.is_correct:
                            score += 1
                    except Choice.DoesNotExist:
                        pass
            
            Result.objects.create(
                student=request.user,
                activity=activity,
                score=score,
                max_score=questions.count()
            )
            
            # --- BADGE LOGIC ---
            if activity.sessions.exists():
                sequence = activity.sessions.first().sequence
                sequence_quizzes = Activity.objects.filter(sessions__sequence=sequence, activity_type='QUIZ').distinct()
                
                total_best_score = 0
                total_max_score = 0
                has_done_all_quizzes = True
                
                for quiz in sequence_quizzes:
                    best_result = Result.objects.filter(student=request.user, activity=quiz).order_by('-score').first()
                    if best_result:
                        total_best_score += best_result.score
                        total_max_score += best_result.max_score
                    else:
                        has_done_all_quizzes = False
                        break
                
                if has_done_all_quizzes and total_max_score > 0:
                    average = total_best_score / total_max_score
                    if average >= 0.7:
                        Badge.objects.get_or_create(student=request.user, sequence=sequence)
                    else:
                        Badge.objects.filter(student=request.user, sequence=sequence).delete()
    
    context = {
        'activity': activity,
        'questions': questions,
        'score': score,
        'max_score': questions.count() if questions else 0,
        'quiz_data': quiz_data, # <-- NOUVEAU : On ajoute les données au contexte
    }
    
    return render(request, 'pedagogy/activity_detail.html', context)


def _catalogue_route(name, user):
    """Route du catalogue ouverte à ce compte, selon son espace."""
    roles = get_user_roles(user)
    if "Concepteur" in roles:
        return f"catalogue_{name}"
    if "Enseignant" in roles:
        return f"teacher_catalogue_{name}"
    raise PermissionDenied


@login_required
def contents_index_legacy(request):
    """Renvoie l'ancienne entrée vers le catalogue."""
    return redirect(_catalogue_route("index", request.user), permanent=True)


@login_required
def subject_detail_legacy(request, subject_id):
    """Renvoie l'ancienne adresse de matière vers le catalogue."""
    get_object_or_404(Matiere, id=subject_id)
    return redirect(
        _catalogue_route("subject", request.user),
        subject_id=subject_id,
        permanent=True,
    )


@login_required
def chapter_detail_legacy(request, chapter_id, subject_id=None):
    """Renvoie une ancienne adresse de chapitre vers le catalogue."""
    filters = {"id": chapter_id}
    if subject_id is not None:
        filters["matiere_id"] = subject_id
    chapter = get_object_or_404(Chapter, **filters)
    return redirect(
        _catalogue_route("chapter", request.user),
        subject_id=chapter.matiere_id,
        chapter_id=chapter.id,
        permanent=True,
    )


@login_required
def sequence_detail_legacy(request, sequence_id, subject_id=None,
                           chapter_id=None):
    """Renvoie une ancienne adresse de séquence vers le catalogue."""
    filters = {"id": sequence_id}
    if chapter_id is not None:
        filters["chapter_id"] = chapter_id
    if subject_id is not None:
        filters["chapter__matiere_id"] = subject_id
    sequence = get_object_or_404(Sequence, **filters)
    return redirect(
        _catalogue_route("sequence", request.user),
        subject_id=sequence.chapter.matiere_id,
        chapter_id=sequence.chapter_id,
        sequence_id=sequence.id,
        permanent=True,
    )


@login_required
def session_detail_legacy(request, session_id, subject_id=None,
                          chapter_id=None, sequence_id=None):
    """Renvoie une ancienne adresse de séance vers le catalogue."""
    filters = {"id": session_id}
    if sequence_id is not None:
        filters["sequence_id"] = sequence_id
    if chapter_id is not None:
        filters["sequence__chapter_id"] = chapter_id
    if subject_id is not None:
        filters["sequence__chapter__matiere_id"] = subject_id
    session = get_object_or_404(Session, **filters)
    return redirect(
        _catalogue_route("session", request.user),
        subject_id=session.sequence.chapter.matiere_id,
        chapter_id=session.sequence.chapter_id,
        sequence_id=session.sequence_id,
        session_id=session.id,
        permanent=True,
    )