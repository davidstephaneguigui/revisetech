"""Espace enseignant : classes, préparation des séances, suivi des élèves."""


from django.urls import reverse

from apps.accounts.templatetags.auth_extras import get_unread_suggestions_count
from apps.classroom.models import (
    ActivitySelection,
    SessionCompletion,
    Suggestion,
    SuggestionRead,
)
from apps.core.models import Notification
from apps.learning.models import (
    Result,
    StudentSequencePlan,
    StudentSessionPlan,
    WhiteboardSubmission,
)
from apps.pedagogy.models import Activity
from apps.testing import RevisetechTestCase, make_user


class StudentFollowUpTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence, self.session, self.quiz = self.make_published_quiz(questions=2)

    def test_teacher_opens_the_profile_of_own_student(self):
        self.login(self.teacher)
        response = self.client.get(reverse("student_profile", args=[self.student.id]))
        self.assertEqual(response.status_code, 200)

    def test_teacher_cannot_open_the_profile_of_another_class_student(self):
        self.login(self.teacher)
        response = self.client.get(reverse("student_profile", args=[self.outsider.id]))
        self.assertEqual(response.status_code, 403)

    def test_student_cannot_read_another_students_results(self):
        self.login(self.outsider)
        response = self.client.get(reverse("student_results", args=[self.student.id]))
        self.assertNotEqual(response.status_code, 200)

    def test_teacher_sends_a_suggestion_to_own_student(self):
        self.login(self.teacher)
        self.client.post(
            reverse("student_results", args=[self.student.id]),
            {"activity": self.quiz.id, "message": "À revoir avant le contrôle."},
        )
        suggestion = Suggestion.objects.get()
        self.assertEqual((suggestion.teacher, suggestion.student), (self.teacher, self.student))
        self.assertFalse(SuggestionRead.objects.filter(suggestion=suggestion).exists())

    def test_the_results_page_offers_both_suggestions(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("student_results", args=[self.student.id])
        )
        self.assertContains(response, 'data-bs-target="#suggestionModal"')
        self.assertContains(
            response, 'data-bs-target="#sessionSuggestionModal"'
        )
        self.assertContains(response, "+ Suggérer une séance")

    def test_teacher_sends_a_session_suggestion_to_a_student(self):
        self.login(self.teacher)
        self.client.post(
            reverse("student_results", args=[self.student.id]),
            {"session": self.session.id, "message": "Revois cette séance."},
        )
        suggestion = Suggestion.objects.get()
        self.assertEqual(
            (suggestion.student, suggestion.session, suggestion.activity),
            (self.student, self.session, None),
        )

    def test_suggestion_list_marks_everything_read(self):
        suggestion = Suggestion.objects.create(
            teacher=self.teacher, student=self.student, activity=self.quiz
        )
        self.login(self.student)
        self.client.get(reverse("suggestion_list"))
        self.assertTrue(
            SuggestionRead.objects.filter(
                suggestion=suggestion, student=self.student
            ).exists()
        )

    def test_notification_page_displays_and_marks_notifications_read(self):
        notification = Notification.objects.create(
            recipient=self.student,
            title="Archivage automatique dans 7 jours",
            message="La séquence sera archivée.",
            key="test-notification",
        )
        self.login(self.student)

        response = self.client.get(reverse("suggestion_list"))

        self.assertContains(response, "Archivage automatique dans 7 jours")
        notification.refresh_from_db()
        self.assertIsNotNone(notification.read_at)

    def test_opening_notifications_does_not_read_another_users_notice(self):
        other = Notification.objects.create(
            recipient=self.outsider,
            title="Pour un autre élève",
            key="test-other",
        )
        self.login(self.student)

        self.client.get(reverse("suggestion_list"))

        other.refresh_from_db()
        self.assertIsNone(other.read_at)

    def test_menu_badge_adds_suggestions_and_notifications(self):
        Suggestion.objects.create(
            teacher=self.teacher, student=self.student, activity=self.quiz
        )
        Notification.objects.create(
            recipient=self.student,
            title="Information",
            key="test-badge",
        )

        self.assertEqual(get_unread_suggestions_count(self.student), 2)

        self.login(self.student)
        self.client.get(reverse("suggestion_list"))

        self.assertEqual(get_unread_suggestions_count(self.student), 0)

    def test_teacher_sends_a_session_suggestion_to_the_whole_class(self):
        sequence, _, _ = self.make_published_quiz()
        session = self.make_session(sequence, order=2, is_validated=True)
        SessionCompletion.objects.create(
            classe=self.classe, session=session, is_included=True
        )
        self.login(self.teacher)

        self.client.post(
            reverse("class_results", args=[self.classe.id]),
            {
                "session": session.id,
                "students": [self.student.id],
                "message": "Toute la classe.",
            },
        )

        suggestion = Suggestion.objects.get()
        self.assertEqual(suggestion.classe, self.classe)
        self.assertIsNone(suggestion.student)
        self.assertEqual(suggestion.session, session)

    def test_a_session_suggestion_reaches_only_the_checked_students(self):
        sequence, _, _ = self.make_published_quiz()
        session = self.make_session(sequence, order=2, is_validated=True)
        SessionCompletion.objects.create(
            classe=self.classe, session=session, is_included=True
        )
        self.classe.students.add(self.outsider)
        self.login(self.teacher)

        self.client.post(
            reverse("class_results", args=[self.classe.id]),
            {"session": session.id, "students": [self.outsider.id]},
        )

        suggestion = Suggestion.objects.get()
        self.assertEqual(suggestion.student, self.outsider)
        self.assertIsNone(suggestion.classe)

    def test_teacher_suggests_an_activity_to_the_whole_class(self):
        _, _, quiz = self.make_published_quiz()
        second = make_user("eleve2")
        self.classe.students.add(second)
        self.login(self.teacher)

        response = self.client.post(
            reverse("class_results", args=[self.classe.id]),
            {"activity": quiz.id, "audience": "all"},
        )

        suggestion = Suggestion.objects.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(suggestion.classe, self.classe)
        self.assertIsNone(suggestion.student)
        self.assertEqual(suggestion.activity, quiz)
        self.assertIsNone(suggestion.session)

    def test_teacher_suggests_an_activity_to_selected_students(self):
        _, _, quiz = self.make_published_quiz()
        self.classe.students.add(self.outsider)
        self.login(self.teacher)

        self.client.post(
            reverse("class_results", args=[self.classe.id]),
            {
                "activity": quiz.id,
                "audience": "selected",
                "students": [self.outsider.id],
            },
        )

        suggestion = Suggestion.objects.get()
        self.assertEqual(suggestion.student, self.outsider)
        self.assertIsNone(suggestion.classe)
        self.assertEqual(suggestion.activity, quiz)

    def test_the_class_suggestion_modal_is_collapsible_with_collective_choice(self):
        self.make_published_quiz()
        self.login(self.teacher)

        response = self.client.get(
            reverse("class_results", args=[self.classe.id])
        )

        self.assertContains(response, 'name="audience"')
        self.assertContains(response, 'value="all"')
        self.assertContains(response, "Tous les élèves de la classe")
        self.assertContains(response, 'data-bs-target="#suggestStudentList"')
        self.assertContains(response, 'id="suggestStudentList"')
        self.assertNotContains(response, "accordion")

    def test_a_class_suggestion_accepts_only_one_target(self):
        sequence, _, quiz = self.make_published_quiz()
        session = self.make_session(
            sequence,
            order=2,
            name="Séance cible",
            is_validated=True,
        )
        SessionCompletion.objects.create(
            classe=self.classe,
            session=session,
            is_included=True,
        )
        self.login(self.teacher)

        self.client.post(
            reverse("class_results", args=[self.classe.id]),
            {
                "activity": quiz.id,
                "session": session.id,
                "audience": "all",
            },
        )

        self.assertFalse(Suggestion.objects.exists())

    def test_the_sequences_page_ignores_a_suggestion_post(self):
        sequence, _, _ = self.make_published_quiz()
        session = self.make_session(sequence, order=2, is_validated=True)
        SessionCompletion.objects.create(
            classe=self.classe, session=session, is_included=True
        )
        self.login(self.teacher)

        response = self.client.post(
            reverse("class_sequences", args=[self.classe.id]),
            {"session": session.id},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Suggestion.objects.exists())

    def test_a_student_outside_the_class_is_never_suggested(self):
        sequence, _, _ = self.make_published_quiz()
        session = self.make_session(sequence, order=2, is_validated=True)
        SessionCompletion.objects.create(
            classe=self.classe, session=session, is_included=True
        )
        self.login(self.teacher)

        self.client.post(
            reverse("class_results", args=[self.classe.id]),
            {"session": session.id, "students": [self.outsider.id]},
        )

        self.assertFalse(Suggestion.objects.exists())

    def test_a_class_suggestion_refuses_a_session_outside_the_class(self):
        other = self.make_sequence(status="VALIDEE", name="Hors classe")
        session = self.make_session(other, is_validated=True)
        self.login(self.teacher)

        self.client.post(
            reverse("class_results", args=[self.classe.id]),
            {"session": session.id, "students": [self.student.id]},
        )

        self.assertFalse(Suggestion.objects.exists())

    def test_the_results_page_shows_a_score_for_each_sequence(self):
        sequence, _, quiz = self.make_published_quiz()
        Result.objects.create(
            student=self.student, activity=quiz, score=5, max_score=10
        )
        self.login(self.teacher)

        response = self.client.get(
            reverse("class_results", args=[self.classe.id])
        )

        self.assertNotContains(response, "accordion")
        scores = {
            item["sequence"]: item["score"]
            for item in response.context["student_data"][0]["sequence_scores"]
        }
        self.assertEqual(scores[sequence], 50.0)

    def test_the_profile_lists_the_sequence_the_student_postponed(self):
        StudentSequencePlan.objects.create(
            student=self.student,
            sequence=self.sequence,
            position=1,
            is_postponed=True,
        )
        self.login(self.teacher)

        response = self.client.get(reverse("student_profile", args=[self.student.id]))

        self.assertEqual(
            [plan.sequence for plan in response.context["postponed_sequences"]],
            [self.sequence],
        )

    def test_the_profile_lists_the_session_the_student_postponed(self):
        StudentSessionPlan.objects.create(
            student=self.student,
            session=self.session,
            position=1,
            is_postponed=True,
        )
        self.login(self.teacher)

        response = self.client.get(reverse("student_profile", args=[self.student.id]))

        self.assertEqual(
            [plan.session for plan in response.context["postponed_sessions"]],
            [self.session],
        )

    def test_a_sequence_of_another_class_stays_out_of_the_profile(self):
        other = self.make_sequence(status="VALIDEE", name="Hors classe")
        StudentSequencePlan.objects.create(
            student=self.student,
            sequence=other,
            position=1,
            is_postponed=True,
        )
        self.login(self.teacher)

        response = self.client.get(reverse("student_profile", args=[self.student.id]))

        self.assertEqual(list(response.context["postponed_sequences"]), [])

    def test_the_profile_states_when_nothing_is_postponed(self):
        self.login(self.teacher)

        response = self.client.get(reverse("student_profile", args=[self.student.id]))

        self.assertContains(response, "Rien n'est en attente.")

    def test_the_profile_counts_the_attempts(self):
        Result.objects.create(
            student=self.student, activity=self.quiz, score=1, max_score=2
        )
        Result.objects.create(
            student=self.student, activity=self.quiz, score=2, max_score=2
        )
        self.login(self.teacher)

        response = self.client.get(reverse("student_profile", args=[self.student.id]))

        self.assertEqual(response.context["attempt_count"], 2)
        self.assertContains(response, "Tentatives")

    def test_the_profile_no_longer_shows_the_detailed_history(self):
        self.login(self.teacher)

        response = self.client.get(reverse("student_profile", args=[self.student.id]))

        self.assertNotContains(response, "Historique des quiz")

    def test_the_profile_sends_a_suggestion_to_the_student(self):
        self.login(self.teacher)

        response = self.client.post(
            reverse("student_profile", args=[self.student.id]),
            {"activity": self.quiz.id, "message": "À revoir avant le contrôle."},
        )

        self.assertRedirects(
            response, reverse("student_profile", args=[self.student.id])
        )
        suggestion = Suggestion.objects.get()
        self.assertEqual(
            (suggestion.teacher, suggestion.student),
            (self.teacher, self.student),
        )

    def test_the_profile_refuses_an_activity_the_student_cannot_open(self):
        ActivitySelection.objects.filter(activity=self.quiz).update(is_used=False)
        self.login(self.teacher)

        response = self.client.post(
            reverse("student_profile", args=[self.student.id]),
            {"activity": self.quiz.id, "message": "À revoir."},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Suggestion.objects.exists())

    def test_the_profile_hides_an_activity_of_a_postponed_sequence(self):
        StudentSequencePlan.objects.create(
            student=self.student,
            sequence=self.sequence,
            position=1,
            is_postponed=True,
        )
        self.login(self.teacher)

        response = self.client.get(reverse("student_profile", args=[self.student.id]))

        self.assertNotIn(
            self.quiz,
            response.context["form"].fields["activity"].queryset,
        )

    def test_the_results_page_refuses_an_activity_the_student_cannot_open(self):
        ActivitySelection.objects.filter(activity=self.quiz).update(is_used=False)
        self.login(self.teacher)

        response = self.client.post(
            reverse("student_results", args=[self.student.id]),
            {"activity": self.quiz.id, "message": "À revoir."},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Suggestion.objects.exists())

    def test_the_results_page_shows_activities_in_a_two_column_accordion(self):
        Result.objects.create(
            student=self.student,
            activity=self.quiz,
            score=1,
            max_score=2,
        )
        self.login(self.teacher)

        response = self.client.get(
            reverse("student_results", args=[self.student.id])
        )

        self.assertContains(response, "studentActivitiesAccordion")
        self.assertContains(response, "row-cols-lg-2")
        self.assertContains(response, self.quiz.title)
        self.assertContains(response, "1 / 2")

    def test_the_teacher_can_open_a_submitted_whiteboard(self):
        whiteboard = Activity.objects.create(
            title="Tableau de test",
            activity_type="WHITEBOARD",
        )
        WhiteboardSubmission.objects.create(
            student=self.student,
            activity=whiteboard,
            snapshot={
                "document": {
                    "store": {
                        "shape:1": {"typeName": "shape", "type": "geo"}
                    }
                }
            },
        )
        Result.objects.create(
            student=self.student,
            activity=whiteboard,
            score=1,
            max_score=1,
        )
        self.login(self.teacher)
        url = reverse(
            "teacher_whiteboard",
            args=[self.student.id, whiteboard.id],
        )

        results_page = self.client.get(
            reverse("student_results", args=[self.student.id])
        )
        response = self.client.get(url)

        self.assertContains(results_page, url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="react-whiteboard-viewer-root"')
        self.assertContains(response, "whiteboard-snapshot-data")

    def test_another_teacher_cannot_open_the_whiteboard(self):
        whiteboard = Activity.objects.create(
            title="Tableau de test",
            activity_type="WHITEBOARD",
        )
        WhiteboardSubmission.objects.create(
            student=self.student,
            activity=whiteboard,
            snapshot={},
        )
        self.login(self.other_teacher)

        response = self.client.get(
            reverse(
                "teacher_whiteboard",
                args=[self.student.id, whiteboard.id],
            )
        )

        self.assertEqual(response.status_code, 404)

