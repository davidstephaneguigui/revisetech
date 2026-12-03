from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.decorators import is_teacher
from apps.classroom.models import Classe
from apps.classroom.utils import get_assignable_sequences

from .navigation import (
    TEACHER_CATALOGUE,
    _chapter_detail,
    _contents_index,
    _sequence_detail,
    _session_detail,
    _subject_detail,
)


@is_teacher
def contents_index(request):
    return _contents_index(request, get_assignable_sequences(request.user), catalogue=TEACHER_CATALOGUE)


@is_teacher
def subject_detail(request, subject_id):
    return _subject_detail(request, subject_id, get_assignable_sequences(request.user), catalogue=TEACHER_CATALOGUE)


@is_teacher
def chapter_detail(request, subject_id, chapter_id):
    return _chapter_detail(request, subject_id, chapter_id, get_assignable_sequences(request.user), catalogue=TEACHER_CATALOGUE)


@is_teacher
def sequence_detail(request, subject_id, chapter_id, sequence_id):
    sequence = get_object_or_404(
        get_assignable_sequences(request.user),
        id=sequence_id,
        chapter_id=chapter_id,
        chapter__matiere_id=subject_id,
    )
    classes = Classe.objects.filter(main_teacher=request.user).order_by("name")
    requested_class = None
    class_id = request.GET.get("classe", "")
    if class_id.isdigit():
        requested_class = classes.filter(pk=class_id).first()
    extra_context = {
        "show_assignment": True,
        "teacher_classes": classes,
        "assigned_class_ids": set(
            classes.filter(sequences=sequence).values_list("id", flat=True)
        ),
        "selected_class_id": requested_class.id if requested_class else None,
        "return_class": requested_class,
    }
    return _sequence_detail(
        request,
        subject_id,
        chapter_id,
        sequence_id,
        get_assignable_sequences(request.user),
        catalogue=TEACHER_CATALOGUE,
        extra_context=extra_context,
    )


@is_teacher
def session_detail(request, subject_id, chapter_id, sequence_id, session_id):
    return _session_detail(request, subject_id, chapter_id, sequence_id, session_id, get_assignable_sequences(request.user), catalogue=TEACHER_CATALOGUE)


@require_POST
@is_teacher
def assign_sequence(request, subject_id, chapter_id, sequence_id):
    """Affecte une séquence prescriptible à une classe de l'enseignant."""
    sequence = get_object_or_404(
        get_assignable_sequences(request.user),
        id=sequence_id,
        chapter_id=chapter_id,
        chapter__matiere_id=subject_id,
    )
    classe = get_object_or_404(
        Classe,
        id=request.POST.get("classe"),
        main_teacher=request.user,
    )
    if classe.sequences.filter(pk=sequence.pk).exists():
        messages.info(
            request,
            f"« {sequence.name} » est déjà affectée à {classe.name}.",
        )
    else:
        classe.sequences.add(sequence)
        messages.success(
            request,
            f"« {sequence.name} » a été affectée à {classe.name}.",
        )
    target = reverse(
        "teacher_catalogue_sequence",
        args=[subject_id, chapter_id, sequence_id],
    )
    if request.GET.get("classe", "").isdigit():
        target = f"{target}?classe={request.GET['classe']}"
    return redirect(target)
