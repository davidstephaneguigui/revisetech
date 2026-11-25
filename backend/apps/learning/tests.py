"""Espace élève : accueil, correction des quiz par l'API, badges."""

import json

from django.contrib.sessions.middleware import SessionMiddleware
from django.test import RequestFactory
from django.urls import reverse

from apps.classroom.models import SessionCompletion
from apps.learning.models import Badge, Result
from apps.learning.preview import clear_preview, resolve_subject, set_preview
from apps.testing import RevisetechTestCase


class QuizApiMixin:
    def submit(self, quiz, answers):
        return self.client.post(
            reverse("api_submit_quiz", args=[quiz.id]),
            data=json.dumps({"answers": answers}),
            content_type="application/json",
        )


class QuizScoringTests(QuizApiMixin, RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence, self.session, self.quiz = self.make_published_quiz(questions=4)
        self.login(self.student)

    def test_all_correct_answers_give_the_full_score(self):
        response = self.submit(self.quiz, self.answers(self.quiz))
        self.assertEqual(
            response.json(), {"status": "success", "score": 4, "max_score": 4}
        )

    def test_score_counts_only_correct_answers(self):
        response = self.submit(self.quiz, self.answers(self.quiz, correct=1))
        self.assertEqual(response.json()["score"], 1)

    def test_missing_answers_count_as_wrong(self):
        self.assertEqual(self.submit(self.quiz, {}).json()["score"], 0)

    def test_choice_from_another_question_is_ignored(self):
        first, second = list(self.quiz.questions.all())[:2]
        foreign_choice = second.choices.get(is_correct=True)
        response = self.submit(self.quiz, {str(first.id): foreign_choice.id})
        self.assertEqual(response.json()["score"], 0)

    def test_result_is_saved_for_the_student(self):
        self.submit(self.quiz, self.answers(self.quiz, correct=3))
        result = Result.objects.get()
        self.assertEqual(
            (result.student, result.activity, result.score, result.max_score),
            (self.student, self.quiz, 3, 4),
        )

    def test_get_request_is_refused(self):
        response = self.client.get(reverse("api_submit_quiz", args=[self.quiz.id]))
        self.assertEqual(response.status_code, 405)

    def test_anonymous_user_cannot_submit(self):
        self.client.logout()
        response = self.submit(self.quiz, self.answers(self.quiz))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Result.objects.count(), 0)

    def test_correct_answers_are_not_sent_to_the_browser(self):
        response = self.client.get(reverse("activity_detail", args=[self.quiz.id]))
        self.assertEqual(response.status_code, 200)
        for question in response.context["quiz_data"]:
            for choice in question["choices"]:
                self.assertEqual(set(choice), {"id", "text"})
        self.assertNotContains(response, "is_correct")


class QuizAccessTests(QuizApiMixin, RevisetechTestCase):
    def test_student_cannot_submit_a_draft_quiz(self):
        """Rapport 2.3 : l'API n'applique pas les règles d'accès de la page du quiz."""
        draft = self.make_sequence(status="EN_COURS")
        quiz = self.make_quiz(self.make_session(draft))
        self.login(self.student)
        response = self.submit(quiz, self.answers(quiz))
        self.assertEqual(Result.objects.count(), 0)
        self.assertIn(response.status_code, (403, 404))

    def test_student_cannot_submit_a_quiz_of_another_class(self):
        """Rapport 2.3 : un élève hors de la classe peut enregistrer un résultat."""
        _, _, quiz = self.make_published_quiz()
        self.login(self.outsider)
        self.submit(quiz, self.answers(quiz))
        self.assertEqual(Result.objects.count(), 0)

    def test_error_response_does_not_leak_python_messages(self):
        """Rapport 2.3 : le message d'exception brut est renvoyé au navigateur."""
        _, _, quiz = self.make_published_quiz()
        self.login(self.student)
        response = self.client.post(
            reverse("api_submit_quiz", args=[quiz.id]),
            data="{json invalide",
            content_type="application/json",
        )
        self.assertNotIn("Expecting", response.json()["message"])


class BadgeTests(QuizApiMixin, RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence, self.session, self.quiz = self.make_published_quiz(questions=10)
        self.login(self.student)

    def test_badge_is_awarded_from_70_percent(self):
        self.submit(self.quiz, self.answers(self.quiz, correct=7))
        self.assertTrue(Badge.objects.filter(student=self.student, sequence=self.sequence).exists())

    def test_no_badge_below_70_percent(self):
        self.submit(self.quiz, self.answers(self.quiz, correct=6))
        self.assertFalse(Badge.objects.exists())

    def test_badge_needs_every_quiz_of_the_sequence(self):
        self.make_quiz(self.session, status="PUBLISHED", title="Second quiz")
        self.submit(self.quiz, self.answers(self.quiz))
        self.assertFalse(Badge.objects.exists())

    def test_badge_is_kept_after_a_weaker_new_attempt(self):
        self.submit(self.quiz, self.answers(self.quiz, correct=9))
        self.submit(self.quiz, self.answers(self.quiz, correct=2))
        self.assertEqual(Badge.objects.count(), 1)

    def test_badge_is_given_only_once(self):
        self.submit(self.quiz, self.answers(self.quiz))
        self.submit(self.quiz, self.answers(self.quiz))
        self.assertEqual(Badge.objects.count(), 1)


class SequenceActivitiesTests(RevisetechTestCase):
    def test_listing_keeps_activities_of_included_sessions(self):
        """Une activité publiée d'une séance incluse reste visible pour l'élève."""
        sequence, _, quiz = self.make_published_quiz()
        self.login(self.student)

        response = self.client.get(
            reverse("api_student_sequence_activities", args=[sequence.id])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["id"] for item in response.json()], [quiz.id])

    def test_listing_hides_activities_of_sessions_excluded_from_the_class(self):
        """Masque les activités d'une séance retirée du programme de la classe.

        La liste doit appliquer la même règle que `can_student_access_activity`,
        sinon l'élève voit une activité qu'il ne peut pas ouvrir.
        """
        sequence, session, _ = self.make_published_quiz()
        SessionCompletion.objects.filter(
            classe=self.classe, session=session
        ).update(is_included=False)
        self.login(self.student)

        response = self.client.get(
            reverse("api_student_sequence_activities", args=[sequence.id])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])


class StudentHomeTests(RevisetechTestCase):
    def test_arena_sends_first_name_with_apostrophe_as_valid_json(self):
        """Verify that React receives the student's first name unchanged."""
        self.student.first_name = "N'Diaye"
        self.student.save(update_fields=["first_name"])
        self.login(self.student)

        response = self.client.get(reverse("student_home"))

        script_tag = '<script id="student-hub-data" type="application/json">'
        self.assertContains(response, script_tag)
        script_content = response.content.decode().split(script_tag, 1)[1]
        student_data = json.loads(script_content.split("</script>", 1)[0])
        self.assertEqual(student_data["firstName"], "N'Diaye")   
    
    def test_sequences_api_lists_assigned_published_sequences(self):
        """Return published sequences assigned to the student's class."""
        sequence, _, _ = self.make_published_quiz()
        self.client.force_login(self.student)

        response = self.client.get(reverse("api_student_sequences"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["id"] for item in response.json()], [sequence.id])

    def test_sequences_api_hides_unassigned_sequences(self):
        """Exclude published sequences that are not assigned to the student."""
        self.make_published_quiz(assign=False)
        self.client.force_login(self.student)

        response = self.client.get(reverse("api_student_sequences"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def test_sequences_api_hides_unvalidated_assigned_sequences(self):
        """Exclude unvalidated sequences even when assigned to the student's class."""
        sequence = self.make_sequence(status="EN_COURS")
        self.classe.sequences.add(sequence)
        self.client.force_login(self.student)

        response = self.client.get(reverse("api_student_sequences"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def test_progression_page_loads_react_with_or_without_trailing_slash(self):
        """Serve the React app when the student opens or refreshes the progress page."""
        self.client.force_login(self.student)
        url = reverse("student_progression")

        for path in (url, url.rstrip("/")):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "learning/arena.html")

    def test_progression_api_works_without_any_result(self):
        """Return an empty progression instead of crashing for a new student."""
        self.make_published_quiz()
        self.client.force_login(self.student)

        response = self.client.get(reverse("api_student_progression"))

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["quizzes_done"], 0)
        self.assertIsNone(data["average_score"])
        self.assertEqual(data["completed_sequences"], 0)
        self.assertEqual(data["total_sequences"], 1)
        self.assertEqual(data["badges"], [])

    def test_progression_api_uses_the_latest_attempt_per_quiz(self):
        """Count repeated attempts once and use the latest score."""
        _, _, quiz = self.make_published_quiz()
        self.client.force_login(self.student)
        Result.objects.create(student=self.student, activity=quiz, score=1, max_score=1)
        Result.objects.create(student=self.student, activity=quiz, score=0, max_score=1)

        response = self.client.get(reverse("api_student_progression"))

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["quizzes_done"], 1)
        self.assertEqual(data["average_score"], 0.0)
        self.assertEqual(data["total_sequences"], 1)

class PreviewSubjectTests(RevisetechTestCase):
    def make_request(self, user):
        request = RequestFactory().get("/eleve/")
        request.user = user
        SessionMiddleware(lambda r: None).process_request(request)
        return request

    def test_without_preview_the_subject_is_the_user(self):
        request = self.make_request(self.student)
        self.assertEqual(resolve_subject(request), self.student)

    def test_a_teacher_previews_a_student_of_their_class(self):
        request = self.make_request(self.teacher)
        set_preview(request, self.student)
        self.assertEqual(resolve_subject(request), self.student)

    def test_a_teacher_cannot_preview_a_student_of_another_class(self):
        request = self.make_request(self.other_teacher)
        set_preview(request, self.student)
        self.assertEqual(resolve_subject(request), self.other_teacher)

    def test_clearing_the_preview_gives_the_user_back(self):
        request = self.make_request(self.teacher)
        set_preview(request, self.student)
        clear_preview(request)
        self.assertEqual(resolve_subject(request), self.teacher)

class PreviewViewTests(RevisetechTestCase):
    def test_a_teacher_gets_the_picker_instead_of_a_redirect(self):
        self.login(self.teacher)
        response = self.client.get(reverse("student_home"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "learning/preview_picker.html")
        self.assertEqual(list(response.context["classes"]), [self.classe])

    def test_a_teacher_previews_a_student_and_sees_the_arena(self):
        self.login(self.teacher)
        response = self.client.post(
            reverse("preview_start", args=[self.student.id]), follow=True
        )
        self.assertTemplateUsed(response, "learning/arena.html")
        self.assertEqual(
            response.context["student_data"]["username"], self.student.username
        )

    def test_a_teacher_cannot_preview_a_student_of_another_class(self):
        self.login(self.other_teacher)
        response = self.client.post(reverse("preview_start", args=[self.student.id]))
        self.assertEqual(response.status_code, 404)
        self.assertNotIn("preview_student", self.client.session)

    def test_leaving_the_preview_returns_to_the_picker(self):
        self.login(self.teacher)
        self.client.post(reverse("preview_start", args=[self.student.id]))
        self.client.post(reverse("preview_stop"))
        response = self.client.get(reverse("student_home"))
        self.assertTemplateUsed(response, "learning/preview_picker.html")

    def test_a_preview_reads_the_sequences_of_the_previewed_student(self):
        self.make_published_quiz()
        self.login(self.teacher)
        self.client.post(reverse("preview_start", args=[self.student.id]))
        response = self.client.get(reverse("api_student_sequences"))
        self.assertEqual(len(response.json()), 1)

    def test_a_preview_cannot_submit_a_quiz(self):
        _, _, quiz = self.make_published_quiz()
        self.login(self.teacher)
        self.client.post(reverse("preview_start", args=[self.student.id]))
        response = self.client.post(
            reverse("api_submit_quiz", args=[quiz.id]),
            data=json.dumps({"answers": {}}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Result.objects.filter(student=self.student).exists())