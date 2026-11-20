import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F, Q
from django.http import HttpRequest, HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.decorators import can_enroll_as_student, get_user_roles
from apps.classroom.enrollment import enroll_student
from apps.classroom.forms import JoinClassForm
from apps.classroom.models import ActivitySelection, Classe
from apps.learning.serializers import QuizSerializer, StudentSequenceSerializer
from apps.pedagogy.models import Activity, Choice, Sequence
from apps.pedagogy.views.activities import can_view_unpublished

from ..models import Badge, Result


@login_required
def student_home(request: HttpRequest) -> HttpResponse:
    user = request.user
    if user.is_superuser or user.groups.filter(
        name__in=('Enseignant', 'Concepteur', 'Régulateur', 'Administrateur')
    ).exists():
        return redirect('dashboard_redirect')
    
    student_data = {
        'firstName': user.first_name or user.get_username(),
        'lastName': user.last_name,
        'username': user.get_username(),
        'classes': list(user.student_classes.order_by('name').values_list('name', flat=True)),
    }
    return render(request, 'learning/arena.html', {'student_data': student_data})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_student_sequences(request):
    """Return published sequences assigned to the student's classes."""
    if 'Enseignant' in get_user_roles(request.user):
        raise PermissionDenied()

    sequences = (
        Sequence.objects
        .filter(classes__students=request.user, status='PUBLISHED')
        .select_related('chapter__matiere')
        .distinct()
        .order_by('chapter__matiere__name', 'chapter__name', 'name', 'pk')
    )
    serializer = StudentSequenceSerializer(sequences, many=True)
    return Response(serializer.data)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_student_sequence_activities(request, sequence_id):
    """List the published activities available to the student in a sequence."""
    if 'Enseignant' in get_user_roles(request.user):
        raise PermissionDenied()

    visible_sequences = Sequence.objects.filter(
        classes__students=request.user,
        status='PUBLISHED',
    ).distinct()
    sequence = get_object_or_404(visible_sequences, pk=sequence_id)
    student_classes = sequence.classes.filter(students=request.user)

    activities = (
        Activity.objects.filter(
            sessions__sequence=sequence,
            sessions__status='PUBLISHED',
            status='PUBLISHED',
        )
        .filter(
            Q(is_local=True, classe__in=student_classes)
            | Q(
                is_local=False,
                selections__classe__in=student_classes,
                selections__is_used=True,
            )
        )
        .values(
            'id',
            'title',
            'activity_type',
            session_id=F('sessions__pk'),
            session_name=F('sessions__name'),
            session_order=F('sessions__order'),
        )
        .order_by('session_order', 'session_id', 'title', 'pk')
        .distinct()
    )
    return Response(list(activities))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_student_progression(request):
    """Summarize the student's latest scored attempt for each quiz."""
    if 'Enseignant' in get_user_roles(request.user):
        raise PermissionDenied()

    attempts = (
        Result.objects
        .filter(student=request.user, activity__activity_type='QUIZ', max_score__gt=0)
        .order_by('activity_id', '-date_attempt', '-pk')
        .values_list('activity_id', 'score', 'max_score')
    )

    grades_by_quiz = {}
    for activity_id, score, max_score in attempts:
        grades_by_quiz.setdefault(activity_id, 20 * score / max_score)

    quizzes_done = len(grades_by_quiz)
    average_score = None
    if quizzes_done:
        average_score = round(sum(grades_by_quiz.values()) / quizzes_done, 1)

        visible_sequences = Sequence.objects.filter(
        classes__students=request.user,
        status='PUBLISHED',
    ).distinct()
    badges = Badge.objects.filter(student=request.user)

    return Response({
        'quizzes_done': quizzes_done,
        'average_score': average_score,
        'completed_sequences': badges.filter(sequence__in=visible_sequences).count(),
        'total_sequences': visible_sequences.count(),
        'badges': list(
            badges.order_by('-date_obtained').values(
                'id', 'sequence__name', 'date_obtained'
            )
        ),
    })


@login_required
def student_progression(request):
    """
    Display the student's progression, including badges and average scores.
    """
   
    badges = Badge.objects.filter(student=request.user).order_by('-date_obtained')
    
    student_classes = request.user.student_classes.all()
    # Calculate total badges available (only published sequences)
    total_sequences = Sequence.objects.filter(classes__in=student_classes, status='PUBLISHED').distinct().count()
    
    context = {
        'badges': badges,
        'total_sequences': total_sequences,
    }
    
    return render(request, 'learning/progression.html', context)


@require_POST
@login_required
def api_submit_quiz(request, activity_id):
    try:
        data = json.loads(request.body)
        answers = data.get('answers', {}) 
        
        activity = get_object_or_404(Activity, id=activity_id)
        
        # --- SÉCURITÉ 2.3 : Même logique que activity_detail ---
        if not can_view_unpublished(request.user) and activity.status != 'PUBLISHED':
            return JsonResponse({'status': 'error', 'message': 'Quiz non disponible.'}, status=403)
            
        if not can_view_unpublished(request.user):
            student_classes = request.user.student_classes.all()
            
            if activity.is_local:
                if activity.classe not in student_classes:
                    return JsonResponse({'status': 'error', 'message': 'Vous n\'avez pas accès à cette activité.'}, status=403)
            else:
                is_selected = ActivitySelection.objects.filter(
                    classe__in=student_classes, 
                    activity=activity, 
                    is_used=True
                ).exists()
                if not is_selected:
                    return JsonResponse({'status': 'error', 'message': 'Vous n\'avez pas accès à cette activité.'}, status=403)
        
        # --- Suite inchangée ---
        questions = activity.questions.all()
        score = 0
        max_score = questions.count()
        
        for q in questions:
            selected_choice_id = answers.get(str(q.id))
            if selected_choice_id:
                try:
                    choice = q.choices.get(id=selected_choice_id)
                    if choice.is_correct:
                        score += 1
                except Choice.DoesNotExist:
                    pass

        Result.objects.create(
            student=request.user,
            activity=activity,
            score=score,
            max_score=max_score
        )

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

        return JsonResponse({'status': 'success', 'score': score, 'max_score': max_score})
        
    except Exception:
        return JsonResponse({'status': 'error', 'message': 'Une erreur est survenue lors de la soumission du quiz.'}, status=400)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_get_quiz(request, activity_id):
    """
    Renvoie les données d'un quiz au format JSON pour le Frontend React.
    """
    activity = get_object_or_404(Activity, id=activity_id)
    
    if activity.activity_type != 'QUIZ':
        return Response({'error': "Cette activité n'est pas un quiz."}, status=400)

    # --- SÉCURITÉ 3.5 : Même logique que api_submit_quiz et activity_detail ---
    if not can_view_unpublished(request.user) and activity.status != 'PUBLISHED':
        return Response({'error': "Quiz non disponible."}, status=403)

    if not can_view_unpublished(request.user):
        student_classes = request.user.student_classes.all()
        
        if activity.is_local:
            if activity.classe not in student_classes:
                return Response({'error': "Vous n'avez pas accès à cette activité."}, status=403)
        else:
            is_selected = ActivitySelection.objects.filter(
                classe__in=student_classes, 
                activity=activity, 
                is_used=True
            ).exists()
            if not is_selected:
                return Response({'error': "Vous n'avez pas accès à cette activité."}, status=403)

    # Le sérialiseur fait le travail de transformation en JSON
    serializer = QuizSerializer(activity)
    return Response(serializer.data)


@login_required
def join_class(request):
    """
    Allow a student to join a class using an invitation code.
    """
    if not can_enroll_as_student(request.user):
        return HttpResponseForbidden("Ce formulaire est réservé aux élèves.")

    form = JoinClassForm()

    if request.method == 'POST':
        form = JoinClassForm(request.POST)
        if form.is_valid():
            code = form.cleaned_data['code_invitation'].upper()
            try:
                classe = Classe.objects.get(code_invitation=code)
                enroll_student(classe, request.user)
                messages.success(request, f"Tu as rejoint la classe {classe.name} !")
                return redirect('student_home')
            except Classe.DoesNotExist:
                form.add_error('code_invitation', "Ce code d'invitation n'est pas valide.")

    context = {
        'form': form,
    }
    return render(request, 'learning/join_class.html', context)
