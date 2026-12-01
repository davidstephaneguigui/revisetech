from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.classroom.models import ActivitySelection, SessionCompletion
from apps.classroom.utils import can_student_access_activity
from apps.learning.models import Badge, Result

from ..models import Activity, Chapter, Choice, Matiere, Sequence, Session, SessionActivity
from .activities import can_view_unpublished


def _content_trail(subject, chapter=None, sequence=None, session=None):
    """Fil d'Ariane des contenus, construit depuis la donnée."""
    trail = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
        {"label": "Mes contenus", "url": reverse("catalogue_index")},
        {
            "label": subject.name,
            "url": reverse("catalogue_subject", args=[subject.id]),
        },
    ]
    if chapter is None:
        trail[-1]["url"] = None
        return trail

    trail.append({
        "label": chapter.name,
        "url": reverse("catalogue_chapter", args=[subject.id, chapter.id]),
    })
    if sequence is None:
        trail[-1]["url"] = None
        return trail

    trail.append({
        "label": sequence.name,
        "url": reverse(
            "catalogue_sequence",
            args=[subject.id, chapter.id, sequence.id],
        ),
    })
    if session is None:
        trail[-1]["url"] = None
        return trail

    trail.append({
        "label": session.name,
        "url": reverse(
            "catalogue_session",
            args=[subject.id, chapter.id, sequence.id, session.id],
        ),
    })
    trail[-1]["url"] = None
    return trail


@login_required
def contents_index(request):
    """Liste les matières qui portent du contenu visible."""
    subjects = Matiere.objects.filter(chapters__isnull=False)
    if not can_view_unpublished(request.user):
        subjects = subjects.filter(chapters__sequences__status="VALIDEE")
    subjects = subjects.distinct().order_by("name")

    breadcrumbs = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
        {"label": "Mes contenus", "url": None},
    ]
    return render(
        request,
        "pedagogy/contents_index.html",
        {"subjects": subjects, "breadcrumbs": breadcrumbs},
    )


@login_required
def subject_detail(request, subject_id):
    """
    Display the chapters (modules) of a specific subject.
    """
    subject = get_object_or_404(Matiere, id=subject_id)
    
    # Check if the user has the right to see unpublished chapters
    if can_view_unpublished(request.user):
        chapters = subject.chapters.all()
    else:
        # Students only see chapters with a validated sequence
        chapters = subject.chapters.filter(
            sequences__status='VALIDEE'
        ).distinct()
        
    context = {
        'subject': subject,
        'chapters': chapters,
        'breadcrumbs': _content_trail(subject),
    }
    
    return render(request, 'pedagogy/subject_detail.html', context)


@login_required
def chapter_detail(request, subject_id, chapter_id):
    """
    Display the sequences of a specific chapter.

    The URL carries the subject: a chapter asked under another subject
    gives a 404.
    """
    chapter = get_object_or_404(Chapter, id=chapter_id, matiere_id=subject_id)
    
    if can_view_unpublished(request.user):
        sequences = chapter.sequences.all()
    else:
        # Students only see validated sequences
        sequences = chapter.sequences.filter(status='VALIDEE')
        if not sequences.exists():
            raise Http404("Ce chapitre n'est pas encore publié.")
        
    context = {
        'chapter': chapter,
        'sequences': sequences,
        'breadcrumbs': _content_trail(chapter.matiere, chapter),
    }
    
    return render(request, 'pedagogy/chapter_detail.html', context)


@login_required
def sequence_detail(request, subject_id, chapter_id, sequence_id):
    """
    Display the sessions of a specific sequence.

    The URL carries the subject and the chapter: a mismatch gives a 404.
    """
    sequence = get_object_or_404(
        Sequence,
        id=sequence_id,
        chapter_id=chapter_id,
        chapter__matiere_id=subject_id,
    )
    
    # Security check: Students cannot access unvalidated sequences
    if not can_view_unpublished(request.user) and sequence.status != 'VALIDEE':
        raise Http404("Cette séquence n'est pas encore validée.")
    
    if can_view_unpublished(request.user):
        sessions = sequence.sessions.all()
    else:
        # Students only see published sessions
        sessions = sequence.sessions.filter(is_validated=True)
        
    context = {
        'sequence': sequence,
        'sessions': sessions,
        'breadcrumbs': _content_trail(
            sequence.chapter.matiere,
            sequence.chapter,
            sequence,
        ),
    }
    
    return render(request, 'pedagogy/sequence_detail.html', context)


@login_required
def session_detail(request, subject_id, chapter_id, sequence_id, session_id):
    """
    Display the activities of a specific session.

    The URL carries subject, chapter and sequence: a mismatch gives a 404.
    """
    session = get_object_or_404(
        Session,
        id=session_id,
        sequence_id=sequence_id,
        sequence__chapter_id=chapter_id,
        sequence__chapter__matiere_id=subject_id,
    )
    
    # Security check: Students cannot access unvalidated sessions
    if not can_view_unpublished(request.user) and not session.is_validated:
        raise Http404("Cette séance n'est pas encore validée.")
    
    if can_view_unpublished(request.user):
        activities = session.activities.all()
    else:
        excluded_class_ids = SessionCompletion.objects.filter(
            session=session,
            is_included=False,
        ).values_list('classe_id', flat=True)

        eligible_classes = request.user.student_classes.filter(
            sequences=session.sequence,
        ).exclude(pk__in=excluded_class_ids)

        selected_global_ids = ActivitySelection.objects.filter(
            classe__in=eligible_classes,
            is_used=True,
        ).values_list('activity_id', flat=True)

        validated_activity_ids = SessionActivity.objects.filter(
            session=session,
            is_validated=True,
        ).values_list('activity_id', flat=True)

        activities = session.activities.filter(
            Q(is_local=True, classe__in=eligible_classes)
            | (
                Q(is_local=False, id__in=selected_global_ids)
                & Q(id__in=validated_activity_ids)
            )
        ).distinct()
        
    context = {
        'session': session,
        'activities': activities,
        'breadcrumbs': _content_trail(
            session.sequence.chapter.matiere,
            session.sequence.chapter,
            session.sequence,
            session,
        ),
    }
    
    return render(request, 'pedagogy/session_detail.html', context)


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


@login_required
def contents_index_legacy(request):
    """Renvoie l'ancienne entrée vers le catalogue."""
    return redirect("catalogue_index", permanent=True)


@login_required
def subject_detail_legacy(request, subject_id):
    """Renvoie l'ancienne adresse de matière vers le catalogue."""
    get_object_or_404(Matiere, id=subject_id)
    return redirect(
        "catalogue_subject",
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
        "catalogue_chapter",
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
        "catalogue_sequence",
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
        "catalogue_session",
        subject_id=session.sequence.chapter.matiere_id,
        chapter_id=session.sequence.chapter_id,
        sequence_id=session.sequence_id,
        session_id=session.id,
        permanent=True,
    )