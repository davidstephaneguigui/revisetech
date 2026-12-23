"""Espace élève : accueil, correction des quiz par l'API, badges."""

from django.urls import reverse

from apps.classroom.models import (
    SessionCompletion,
    Suggestion,
    SuggestionRead,
)
from apps.learning.models import (
    StudentSequencePlan,
)
from apps.pedagogy.models import SessionActivity
from apps.testing import RevisetechTestCase


class SuggestionApiTests(RevisetechTestCase):
    def make_suggestion(self, activity, student, message=""):
        return Suggestion.objects.create(
            teacher=self.teacher,
            student=student,
            activity=activity,
            message=message,
        )

    def test_the_student_sees_their_suggestions_newest_first(self):
        sequence, _, quiz = self.make_published_quiz()
        older = self.make_suggestion(quiz, self.student, "Relis le cours")
        newer = self.make_suggestion(quiz, self.student)
        self.login(self.student)

        payload = self.client.get(reverse("api_student_suggestions")).json()

        self.assertEqual([item["id"] for item in payload], [newer.id, older.id])
        self.assertEqual(payload[0]["activity_title"], quiz.title)
        self.assertEqual(payload[0]["sequence_name"], sequence.name)
        self.assertEqual(payload[0]["activity_id"], quiz.id)
        self.assertEqual(payload[0]["sequence_id"], sequence.id)
        self.assertEqual(payload[0]["message"], "")
        self.assertFalse(any(item["is_read"] for item in payload))

    def test_a_suggestion_to_another_student_stays_hidden(self):
        _, _, quiz = self.make_published_quiz()
        self.make_suggestion(quiz, self.outsider)
        self.login(self.student)

        payload = self.client.get(reverse("api_student_suggestions")).json()

        self.assertEqual(payload, [])

    def test_a_suggestion_on_a_postponed_sequence_stays_hidden(self):
        sequence, _, quiz = self.make_published_quiz()
        StudentSequencePlan.objects.create(
            student=self.student,
            sequence=sequence,
            position=1,
            is_postponed=True,
        )
        self.make_suggestion(quiz, self.student)
        self.login(self.student)

        payload = self.client.get(reverse("api_student_suggestions")).json()

        self.assertEqual(payload, [])

    def test_a_suggestion_on_a_sequence_under_review_stays_hidden(self):
        sequence, _, quiz = self.make_published_quiz()
        sequence.status = "SOUMISE"
        sequence.creator = self.teacher
        sequence.save(update_fields=["status", "creator"])
        self.make_suggestion(quiz, self.student)
        self.login(self.student)

        payload = self.client.get(reverse("api_student_suggestions")).json()

        self.assertEqual(payload, [])

    def test_the_suggestion_points_at_the_sequence_the_student_can_open(self):
        other = self.make_sequence(status="VALIDEE", name="Séquence hors classe")
        sequence, _, quiz = self.make_published_quiz()
        session = self.make_session(other, is_validated=True)
        SessionActivity.objects.create(
            session=session, activity=quiz, is_validated=True
        )
        self.make_suggestion(quiz, self.student)
        self.login(self.student)

        payload = self.client.get(reverse("api_student_suggestions")).json()

        self.assertEqual(payload[0]["sequence_id"], sequence.id)
        self.assertEqual(payload[0]["sequence_name"], sequence.name)

    def test_a_session_suggestion_points_at_its_sequence(self):
        sequence, session, _ = self.make_published_quiz()
        Suggestion.objects.create(
            teacher=self.teacher, student=self.student, session=session
        )
        self.login(self.student)

        payload = self.client.get(reverse("api_student_suggestions")).json()

        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["target"], "session")
        self.assertEqual(payload[0]["session_id"], session.id)
        self.assertEqual(
            payload[0]["activity_title"],
            f"Séance {session.order} : {session.name}",
        )
        self.assertEqual(payload[0]["sequence_id"], sequence.id)

    def test_a_session_suggestion_on_a_postponed_sequence_stays_hidden(self):
        sequence, session, _ = self.make_published_quiz()
        StudentSequencePlan.objects.create(
            student=self.student,
            sequence=sequence,
            position=1,
            is_postponed=True,
        )
        Suggestion.objects.create(
            teacher=self.teacher, student=self.student, session=session
        )
        self.login(self.student)

        payload = self.client.get(reverse("api_student_suggestions")).json()

        self.assertEqual(payload, [])

    def test_a_class_suggestion_reaches_every_student(self):
        sequence, session, _ = self.make_published_quiz()
        Suggestion.objects.create(
            teacher=self.teacher, classe=self.classe, session=session
        )
        self.login(self.student)

        payload = self.client.get(reverse("api_student_suggestions")).json()

        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["session_id"], session.id)
        self.assertFalse(payload[0]["is_read"])

    def test_a_class_suggestion_stays_hidden_from_outsiders(self):
        _, session, _ = self.make_published_quiz()
        Suggestion.objects.create(
            teacher=self.teacher, classe=self.classe, session=session
        )
        self.login(self.outsider)

        payload = self.client.get(reverse("api_student_suggestions")).json()

        self.assertEqual(payload, [])

    def test_reading_a_class_suggestion_leaves_classmates_unread(self):
        _, session, _ = self.make_published_quiz()
        suggestion = Suggestion.objects.create(
            teacher=self.teacher, classe=self.classe, session=session
        )
        self.classe.students.add(self.outsider)
        self.login(self.student)

        self.client.post(
            reverse("api_mark_suggestion_read", args=[suggestion.id])
        )

        self.assertTrue(
            SuggestionRead.objects.filter(
                suggestion=suggestion, student=self.student
            ).exists()
        )
        self.assertFalse(
            SuggestionRead.objects.filter(
                suggestion=suggestion, student=self.outsider
            ).exists()
        )

    def test_the_suggestion_skips_a_session_where_the_activity_is_not_validated(self):
        other = self.make_sequence(status="VALIDEE", name="Séquence incomplète")
        self.classe.sequences.add(other)
        sequence, _, quiz = self.make_published_quiz()
        session = self.make_session(other, is_validated=True)
        SessionCompletion.objects.create(
            classe=self.classe, session=session, is_included=True
        )
        SessionActivity.objects.create(
            session=session, activity=quiz, is_validated=False
        )
        self.make_suggestion(quiz, self.student)
        self.login(self.student)

        payload = self.client.get(reverse("api_student_suggestions")).json()

        self.assertEqual(payload[0]["sequence_id"], sequence.id)

    def test_marking_every_suggestion_read(self):
        _, _, quiz = self.make_published_quiz()
        first = self.make_suggestion(quiz, self.student)
        second = self.make_suggestion(quiz, self.student)
        self.login(self.student)

        response = self.client.post(reverse("api_mark_suggestions_read"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["updated"], 2)
        self.assertEqual(
            SuggestionRead.objects.filter(
                suggestion_id__in=[first.pk, second.pk]
            ).count(),
            2,
        )

    def test_marking_read_leaves_the_other_student_alone(self):
        _, _, quiz = self.make_published_quiz()
        mine = self.make_suggestion(quiz, self.student)
        theirs = self.make_suggestion(quiz, self.outsider)
        self.login(self.student)

        self.client.post(reverse("api_mark_suggestions_read"))

        self.assertTrue(
            SuggestionRead.objects.filter(
                suggestion=mine, student=self.student
            ).exists()
        )
        self.assertFalse(
            SuggestionRead.objects.filter(suggestion=theirs).exists()
        )

    def test_previewing_the_student_does_not_mark_the_suggestions_read(self):
        _, _, quiz = self.make_published_quiz()
        suggestion = self.make_suggestion(quiz, self.student)
        self.login(self.teacher)
        self.client.post(reverse("preview_start", args=[self.student.id]))

        response = self.client.post(reverse("api_mark_suggestions_read"))

        self.assertEqual(response.json()["updated"], 0)
        self.assertFalse(
            SuggestionRead.objects.filter(suggestion=suggestion).exists()
        )

    def test_marking_one_suggestion_read_leaves_the_other_unread(self):
        _, _, quiz = self.make_published_quiz()
        first = self.make_suggestion(quiz, self.student)
        second = self.make_suggestion(quiz, self.student)
        self.login(self.student)

        response = self.client.post(
            reverse("api_mark_suggestion_read", args=[first.id])
        )

        self.assertEqual(response.json()["updated"], 1)
        self.assertTrue(
            SuggestionRead.objects.filter(suggestion=first).exists()
        )
        self.assertFalse(
            SuggestionRead.objects.filter(suggestion=second).exists()
        )

    def test_marking_the_same_suggestion_twice_updates_nothing(self):
        _, _, quiz = self.make_published_quiz()
        suggestion = self.make_suggestion(quiz, self.student)
        SuggestionRead.objects.create(suggestion=suggestion, student=self.student)
        self.login(self.student)

        response = self.client.post(
            reverse("api_mark_suggestion_read", args=[suggestion.id])
        )

        self.assertEqual(response.json()["updated"], 0)

    def test_another_student_suggestion_cannot_be_marked_read(self):
        _, _, quiz = self.make_published_quiz()
        theirs = self.make_suggestion(quiz, self.outsider)
        self.login(self.student)

        response = self.client.post(
            reverse("api_mark_suggestion_read", args=[theirs.id])
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(
            SuggestionRead.objects.filter(suggestion=theirs).exists()
        )

    def test_previewing_the_student_does_not_mark_one_suggestion_read(self):
        _, _, quiz = self.make_published_quiz()
        suggestion = self.make_suggestion(quiz, self.student)
        self.login(self.teacher)
        self.client.post(reverse("preview_start", args=[self.student.id]))

        response = self.client.post(
            reverse("api_mark_suggestion_read", args=[suggestion.id])
        )

        self.assertEqual(response.json()["updated"], 0)
        self.assertFalse(
            SuggestionRead.objects.filter(suggestion=suggestion).exists()
        )

    def test_clearing_removes_individual_suggestions_that_were_read(self):
        _, _, quiz = self.make_published_quiz()
        read = self.make_suggestion(quiz, self.student)
        unread = self.make_suggestion(quiz, self.student)
        SuggestionRead.objects.create(suggestion=read, student=self.student)
        self.login(self.student)

        response = self.client.post(reverse("api_clear_read_suggestions"))

        self.assertEqual(response.json()["removed"], 1)
        self.assertEqual(
            list(Suggestion.objects.values_list("pk", flat=True)), [unread.pk]
        )

    def test_clearing_hides_a_class_suggestion_for_that_student_only(self):
        _, session, _ = self.make_published_quiz()
        suggestion = Suggestion.objects.create(
            teacher=self.teacher, classe=self.classe, session=session
        )
        self.classe.students.add(self.outsider)
        SuggestionRead.objects.create(
            suggestion=suggestion, student=self.student
        )
        self.login(self.student)

        self.client.post(reverse("api_clear_read_suggestions"))

        payload = self.client.get(reverse("api_student_suggestions")).json()
        self.assertEqual(payload, [])

        self.login(self.outsider)
        payload = self.client.get(reverse("api_student_suggestions")).json()
        self.assertEqual(len(payload), 1)

    def test_clearing_keeps_unread_class_suggestions(self):
        _, session, _ = self.make_published_quiz()
        Suggestion.objects.create(
            teacher=self.teacher, classe=self.classe, session=session
        )
        self.login(self.student)

        response = self.client.post(reverse("api_clear_read_suggestions"))

        self.assertEqual(response.json()["removed"], 0)
        payload = self.client.get(reverse("api_student_suggestions")).json()
        self.assertEqual(len(payload), 1)

    def test_previewing_does_not_clear_the_suggestions(self):
        _, _, quiz = self.make_published_quiz()
        suggestion = self.make_suggestion(quiz, self.student)
        SuggestionRead.objects.create(
            suggestion=suggestion, student=self.student
        )
        self.login(self.teacher)
        self.client.post(reverse("preview_start", args=[self.student.id]))

        response = self.client.post(reverse("api_clear_read_suggestions"))

        self.assertEqual(response.json()["removed"], 0)
        self.assertTrue(Suggestion.objects.filter(pk=suggestion.pk).exists())

