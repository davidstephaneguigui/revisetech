from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.forms import inlineformset_factory
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.decorators import is_designer
from apps.pedagogy.models import Activity, Choice, Question
from apps.pedagogy.services import (
    activity_is_read_only,
    flag_activity_sequences_for_review,
    position_slots_input_mode,
)

from ..forms import ActivityForm, ChoiceForm, QuestionForm
from .proposals import _editable_sessions


def _redirect_if_activity_read_only(request, activity):
    """Redirect when the activity belongs to a finished or archived sequence."""
    if not activity_is_read_only(activity):
        return None

    messages.error(
        request,
        "Cette activité appartient à une séquence validée ou archivée : "
        "elle est en lecture seule.",
    )
    session = (
        activity.sessions.filter(sequence__creator=request.user)
        .order_by("pk")
        .first()
    )
    if session is None:
        return redirect("designer_dashboard")
    return redirect(
        "manage_session",
        sequence_id=session.sequence_id,
        session_id=session.pk,
    )


@login_required
@is_designer
def edit_activity(request, activity_id):
    """Display and save edits to an activity owned or linked to the designer."""
    activity = get_object_or_404(
        Activity.objects.filter(
            Q(sessions__sequence__creator=request.user) | Q(creator=request.user)
        ).distinct(),
        pk=activity_id,
    )
    session = (
        activity.sessions.filter(sequence__creator=request.user)
        .select_related("sequence__chapter")
        .order_by("pk")
        .first()
    )

    blocked = _redirect_if_activity_read_only(request, activity)
    if blocked is not None:
        return blocked

    if request.method == "POST":
        form = ActivityForm(request.POST, request.FILES, instance=activity)
        if form.is_valid():
            form.save()
            flag_activity_sequences_for_review(activity)
            messages.success(request, "L’activité a été modifiée avec succès.")
            if session is None:
                return redirect("edit_activity", activity_id=activity.pk)
            return redirect("manage_session", session_id=session.pk)
    else:
        form = ActivityForm(instance=activity)

    breadcrumbs = [
        {"label": "Accueil", "url": reverse("dashboard_home")},
    ]
    if session is not None:
        sequence = session.sequence
        chapter = sequence.chapter
        breadcrumbs.extend(
            [
                {
                    "label": chapter.name,
                    "url": reverse("designer_chapter_detail", args=[chapter.pk]),
                },
                {
                    "label": sequence.name,
                    "url": reverse("manage_sequence", args=[sequence.pk]),
                },
                {
                    "label": session.name,
                    "url": reverse("manage_session", args=[session.pk]),
                },
            ]
        )
    else:
        breadcrumbs.append(
            {"label": "Banque des activités", "url": reverse("activity_bank")}
        )
    breadcrumbs.append({"label": activity.title, "url": None})

    return render(
        request,
        "authoring/edit_activity.html",
        {
            "activity": activity,
            "form": form,
            "breadcrumbs": breadcrumbs,
            "session": session,
            "editable_sessions": (
                _editable_sessions(request.user)
                if activity.creator_id == request.user.pk
                else None
            ),
        },
    )


@require_POST
@login_required
@is_designer
def delete_question(request, question_id):
    """
    Delete a specific question and its choices.
    """
    question = get_object_or_404(
        Question.objects.filter(
            Q(activity__sessions__sequence__creator=request.user)
            | Q(activity__creator=request.user)
        ).distinct(),
        id=question_id,
    )
    activity = question.activity

    blocked = _redirect_if_activity_read_only(request, activity)
    if blocked is not None:
        return blocked

    activity_id = activity.id
    question.delete()
    flag_activity_sequences_for_review(activity)
    messages.success(request, "La question a été supprimée.")
    return redirect('manage_quiz_questions', activity_id=activity_id)


def _apply_question_form(question, form):
    """Validate and attach type-specific payload. Return False on error."""
    order_words = [
        part.strip()
        for part in form.cleaned_data.get('order_words', '').split(',')
        if part.strip()
    ]
    fill_answers = [
        part.strip()
        for part in form.cleaned_data.get('fill_answers', '').split('|')
        if part.strip()
    ]
    position_slots = []
    for line in form.cleaned_data.get('position_slots', '').splitlines():
        if not line.strip():
            continue
        if '|' not in line:
            form.add_error(
                'position_slots',
                "Écrivez une position par ligne au format étiquette | réponse.",
            )
            return False
        label, answer = [
            part.strip() for part in line.split('|', 1)
        ]
        if not label or not answer:
            form.add_error(
                'position_slots',
                "Chaque position doit avoir une étiquette et une réponse.",
            )
            return False
        position_slots.append({"label": label, "answer": answer})
    blank_count = question.text.count('___')

    if question.question_type == 'CHOICE':
        question.payload = {}
    elif question.question_type == 'ORDER_WORDS':
        if len(order_words) < 2:
            form.add_error(
                'order_words',
                "Saisissez au moins deux mots séparés par des virgules.",
            )
            return False
        question.payload = {"words": order_words}
    elif question.question_type == 'FILL_BLANK':
        if blank_count == 0 or blank_count != len(fill_answers):
            form.add_error(
                'fill_answers',
                "Indiquez autant de réponses que de trous ___ dans le texte.",
            )
            return False
        question.payload = {"answers": fill_answers}
    elif question.question_type == 'POSITION_SLOTS':
        if not position_slots:
            form.add_error(
                'position_slots',
                "Indiquez au moins une position au format étiquette | réponse.",
            )
            return False
        question.payload = {
            "positions": position_slots,
            "input_mode": position_slots_input_mode(position_slots),
        }
    return True


@login_required
@is_designer
def manage_quiz_questions(request, activity_id):
    """
    Display the questions of a quiz and handle adding a new one.
    """
    activity = get_object_or_404(
        Activity.objects.filter(
            Q(sessions__sequence__creator=request.user) | Q(creator=request.user)
        ).distinct(),
        id=activity_id,
    )

    blocked = _redirect_if_activity_read_only(request, activity)
    if blocked is not None:
        return blocked
    
    if activity.activity_type not in {'QUIZ', 'EXERCISE'}:
        messages.error(request, "Cette activité n'a pas de questions.")
        session = activity.sessions.first()
        if session is None:
            return redirect('edit_activity', activity_id=activity.id)
        return redirect('manage_session', session_id=session.id)
    
    # Calculate the next order number
    last_question = activity.questions.order_by('-order').first()
    next_order = (last_question.order + 1) if last_question else 1
    
    if request.method == 'POST':
        form = QuestionForm(request.POST)
        if form.is_valid():
            question = form.save(commit=False)
            question.activity = activity
            correct_choice = request.POST.get('correct_choice')

            if question.question_type == 'CHOICE' and not correct_choice:
                form.add_error(None, "Cochez la bonne réponse.")
            elif _apply_question_form(question, form):
                question.save()

                if question.question_type == 'CHOICE':
                    for i in range(1, 5):
                        choice_text = request.POST.get(f'choice_{i}', '').strip()
                        if choice_text:
                            is_correct = (str(i) == correct_choice)
                            Choice.objects.create(
                                question=question,
                                text=choice_text,
                                is_correct=is_correct,
                            )

                flag_activity_sequences_for_review(activity)
                messages.success(request, "La question a été ajoutée avec succès.")
                return redirect('manage_quiz_questions', activity_id=activity.id)
    else:
        # Pre-fill the order field with the next number
        form = QuestionForm(initial={'order': next_order})
        
    context = {
        'activity': activity,
        'questions': activity.questions.all(),
        'form': form,
    }
    
    return render(request, 'authoring/manage_quiz_questions.html', context)


@login_required
@is_designer
def edit_question(request, question_id):
    """Display and save edits to one existing question."""
    question = get_object_or_404(
        Question.objects.filter(
            Q(activity__sessions__sequence__creator=request.user)
            | Q(activity__creator=request.user)
        ).distinct(),
        id=question_id,
    )
    activity = question.activity

    blocked = _redirect_if_activity_read_only(request, activity)
    if blocked is not None:
        return blocked

    if request.method == 'POST':
        form = QuestionForm(request.POST, instance=question)
        if form.is_valid():
            question = form.save(commit=False)
            if _apply_question_form(question, form):
                question.save()
                if question.question_type != 'CHOICE':
                    question.choices.all().delete()
                flag_activity_sequences_for_review(activity)
                messages.success(request, "La question a été modifiée avec succès.")
                return redirect(
                    'manage_quiz_questions',
                    activity_id=activity.id,
                )
    else:
        form = QuestionForm(instance=question)

    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {
            'label': activity.title,
            'url': reverse('edit_activity', args=[activity.id]),
        },
        {
            'label': 'Questions',
            'url': reverse('manage_quiz_questions', args=[activity.id]),
        },
        {'label': 'Modifier la question', 'url': None},
    ]

    return render(
        request,
        'authoring/edit_question.html',
        {
            'question': question,
            'activity': activity,
            'form': form,
            'breadcrumbs': breadcrumbs,
        },
    )


@login_required
@is_designer
def manage_question_choices(request, question_id):
    """
    Display and handle the choices (answers) for a specific question.
    """
    question = get_object_or_404(
        Question.objects.filter(
            Q(activity__sessions__sequence__creator=request.user)
            | Q(activity__creator=request.user)
        ).distinct(),
        id=question_id,
    )

    blocked = _redirect_if_activity_read_only(request, question.activity)
    if blocked is not None:
        return blocked
    
    ChoiceFormSet = inlineformset_factory(
        Question, 
        Choice, 
        form=ChoiceForm, 
        extra=4, # Show 4 empty slots by default
        can_delete=True
    )
    
    if request.method == 'POST':
        formset = ChoiceFormSet(request.POST, instance=question)
        if formset.is_valid():
            formset.save()
            flag_activity_sequences_for_review(question.activity)
            messages.success(request, "Les choix ont été enregistrés avec succès.")
            return redirect('manage_quiz_questions', activity_id=question.activity.id)
    else:
        formset = ChoiceFormSet(instance=question)
        
    context = {
        'question': question,
        'formset': formset,
    }
    
    return render(request, 'authoring/manage_question_choices.html', context)

