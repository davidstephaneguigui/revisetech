from apps.accounts.decorators import is_teacher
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
    return _sequence_detail(request, subject_id, chapter_id, sequence_id, get_assignable_sequences(request.user), catalogue=TEACHER_CATALOGUE)


@is_teacher
def session_detail(request, subject_id, chapter_id, sequence_id, session_id):
    return _session_detail(request, subject_id, chapter_id, sequence_id, session_id, get_assignable_sequences(request.user), catalogue=TEACHER_CATALOGUE)