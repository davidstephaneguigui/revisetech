"""Assigning a validated sequence prepares tracking for the class."""

from django.urls import reverse

from apps.classroom.models import ActivitySelection, Classe, SessionCompletion
from apps.classroom.utils import student_sequence_activities
from apps.testing import RevisetechTestCase


class SequenceAssignmentTests(RevisetechTestCase):
    def test_assigning_a_sequence_creates_sessions_and_selects_activities(self):
        sequence, session, quiz = self.make_published_quiz()
        other_class = Classe.objects.create(
            name="PSTI2D test",
            level="Première",
            specialty="Générale",
            main_teacher=self.teacher,
        )
        other_class.students.add(self.student)
        self.login(self.teacher)

        response = self.client.post(
            reverse(
                "teacher_catalogue_assign",
                args=[self.subject.id, self.chapter.id, sequence.id],
            ),
            {"classe": other_class.id},
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            SessionCompletion.objects.filter(
                classe=other_class,
                session=session,
                is_included=True,
            ).exists()
        )
        self.assertTrue(
            ActivitySelection.objects.filter(
                classe=other_class,
                activity=quiz,
                is_used=True,
            ).exists()
        )
        self.assertTrue(
            student_sequence_activities(self.student, sequence)
            .filter(pk=quiz.pk)
            .exists()
        )
