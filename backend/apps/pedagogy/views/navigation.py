from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, render

from apps.classroom.models import ActivitySelection, SessionCompletion
from apps.learning.models import Badge, Result

from ..models import Activity, Chapter, Choice, Matiere, Sequence, Session
from .activities import can_view_unpublished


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
        # Students only see published chapters
        chapters = subject.chapters.filter(status='PUBLISHED')
        
    context = {
        'subject': subject,
        'chapters': chapters
    }
    
    return render(request, 'pedagogy/subject_detail.html', context)


@login_required
def chapter_detail(request, chapter_id):
    """
    Display the sequences of a specific chapter.
    """
    chapter = get_object_or_404(Chapter, id=chapter_id)
    
    # Security check: Students cannot access unpublished chapters
    if not can_view_unpublished(request.user) and chapter.status != 'PUBLISHED':
        raise Http404("Ce chapitre n'est pas encore publié.")
    
    if can_view_unpublished(request.user):
        sequences = chapter.sequences.all()
    else:
        # Students only see published sequences
        sequences = chapter.sequences.filter(status='PUBLISHED')
        
    context = {
        'chapter': chapter,
        'sequences': sequences
    }
    
    return render(request, 'pedagogy/chapter_detail.html', context)


@login_required
def sequence_detail(request, sequence_id):
    """
    Display the sessions of a specific sequence.
    """
    sequence = get_object_or_404(Sequence, id=sequence_id)
    
    # Security check: Students cannot access unpublished sequences
    if not can_view_unpublished(request.user) and sequence.status != 'PUBLISHED':
        raise Http404("Cette séquence n'est pas encore publiée.")
    
    if can_view_unpublished(request.user):
        sessions = sequence.sessions.all()
    else:
        # Students only see published sessions
        sessions = sequence.sessions.filter(status='PUBLISHED')
        
    context = {
        'sequence': sequence,
        'sessions': sessions
    }
    
    return render(request, 'pedagogy/sequence_detail.html', context)


@login_required
def session_detail(request, session_id):
    """
    Display the activities of a specific session.
    """
    session = get_object_or_404(Session, id=session_id)
    
    # Security check: Students cannot access unpublished sessions
    if not can_view_unpublished(request.user) and session.status != 'PUBLISHED':
        raise Http404("Cette séance n'est pas encore publiée.")
    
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

        activities = session.activities.filter(
            Q(is_local=True, classe__in=eligible_classes)
            | Q(is_local=False, id__in=selected_global_ids, status='PUBLISHED')
        ).distinct()
        
    context = {
        'session': session,
        'activities': activities
    }
    
    return render(request, 'pedagogy/session_detail.html', context)


@login_required
def activity_detail(request, activity_id):
    """
    Display the content of a specific activity and handle quiz submission.
    """
    activity = get_object_or_404(Activity, id=activity_id)
    
    # Security check: Students cannot access unpublished activities
    if not can_view_unpublished(request.user) and activity.status != 'PUBLISHED':
        raise Http404("Cette activité n'est pas encore publiée.")
        
    # --- NOUVELLE SÉCURITÉ POUR LES ÉLÈVES ---
    if not can_view_unpublished(request.user):
        student_classes = request.user.student_classes.all()
        
        if activity.is_local:
            if activity.classe not in student_classes:
                raise Http404("Vous n'avez pas accès à cette activité.")
        else:
            is_selected = ActivitySelection.objects.filter(
                classe__in=student_classes, 
                activity=activity, 
                is_used=True
            ).exists()
            if not is_selected:
                raise Http404("Vous n'avez pas accès à cette activité.")
            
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
