from django.db import transaction

from apps.pedagogy.models import Activity, Choice, Question


@transaction.atomic
def clone_activity(original, *, creator, classe=None):
    """Copy an activity into a local activity, including quiz questions."""
    clone = Activity.objects.create(
        title=f"{original.title} (Copie)",
        content=original.content,
        activity_type=original.activity_type,
        is_local=True,
        creator=creator,
        classe=classe,
    )
    for question in original.questions.prefetch_related("choices"):
        copied_question = Question.objects.create(
            activity=clone,
            text=question.text,
            order=question.order,
        )
        Choice.objects.bulk_create(
            Choice(
                question=copied_question,
                text=choice.text,
                is_correct=choice.is_correct,
            )
            for choice in question.choices.all()
        )
    return clone