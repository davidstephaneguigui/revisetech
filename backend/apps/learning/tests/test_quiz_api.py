"""Student space: home, quiz grading API, badges."""
import json
from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from ai_services.services import (
    MAX_WRITTEN_ANSWER_LENGTH,
    WRITTEN_GRADING_COOLDOWN_SECONDS,
    WrittenAnswerError,
)
from apps.classroom.models import (
    ActivitySelection,
)
from apps.learning.models import (
    Badge,
    Result,
)
from apps.learning.views.quiz import WRITTEN_GRADING_CACHE_KEY
from apps.pedagogy.models import Activity, SessionActivity
from apps.testing import RevisetechTestCase

from .helpers import QuizApiMixin


@override_settings(AI_WRITTEN_GRADING_ENABLED=True)
class WrittenAnswerSubmissionTests(QuizApiMixin, RevisetechTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        _, self.session, _ = self.make_published_quiz(questions=0)
        self.exercise = Activity.objects.create(
            title="Portes logiques", activity_type="EXERCISE"
        )
        self.exercise.sessions.add(self.session)
        SessionActivity.objects.filter(
            session=self.session, activity=self.exercise
        ).update(is_validated=True)
        ActivitySelection.objects.get_or_create(
            classe=self.classe, activity=self.exercise, defaults={"is_used": True}
        )
        self.question = self.exercise.questions.create(
            text="Que fait une porte ET ?",
            question_type="WRITTEN",
            expected_answer="Sa sortie vaut 1 si les deux entrées valent 1.",
            keywords="ET, sortie",
            notion="Porte ET",
            correction="Une porte ET vaut 1 seulement pour deux entrées à 1.",
        )
        self.login(self.student)

    def test_an_exercise_opens_in_the_player(self):
        self.login(self.student)

        response = self.client.get(reverse("api_get_quiz", args=[self.exercise.id]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["questions"][0]["question_type"], "WRITTEN"
        )

    def test_the_model_fraction_scores_the_exercise(self):
        with patch(
            "apps.learning.views.quiz.score_written_answer",
            return_value=(0.75, "Bien"),
        ):
            response = self.submit(
                self.exercise, {str(self.question.id): "la sortie vaut 1"}
            )

        self.assertEqual(response.json()["score"], 1)
        self.assertEqual(response.json()["max_score"], 1)

    def test_the_model_feedback_is_returned_with_the_score(self):
        with patch(
            "apps.learning.views.quiz.score_written_answer",
            return_value=(0.75, "Bien, à préciser."),
        ):
            response = self.submit(
                self.exercise, {str(self.question.id): "la sortie vaut 1"}
            )

        self.assertEqual(
            response.json()["feedback"],
            [{"question_id": self.question.id, "feedback": "Bien, à préciser."}],
        )
        data = response.json()
        record = data["questions"][0]
        self.assertEqual(record["status"], "partial")
        self.assertEqual(record["notion"], "Porte ET")
        self.assertEqual(
            record["correction"],
            "Une porte ET vaut 1 seulement pour deux entrées à 1.",
        )
        self.assertIn("à consolider", data["bilan"]["summary"])

    def test_an_empty_feedback_is_left_out(self):
        with patch(
            "apps.learning.views.quiz.score_written_answer",
            return_value=(1.0, "   "),
        ):
            response = self.submit(
                self.exercise, {str(self.question.id): "la sortie vaut 1"}
            )

        self.assertEqual(response.json()["feedback"], [])

    def test_without_a_corrector_the_exercise_is_not_recorded(self):
        with patch(
            "apps.learning.views.quiz.score_written_answer",
            side_effect=WrittenAnswerError("indisponible"),
        ):
            response = self.submit(
                self.exercise, {str(self.question.id): "la sortie vaut 1"}
            )

        self.assertEqual(response.status_code, 503)
        self.assertFalse(Result.objects.filter(activity=self.exercise).exists())

    @override_settings(AI_WRITTEN_GRADING_ENABLED=False)
    def test_a_written_answer_is_refused_when_grading_is_disabled(self):
        response = self.submit(
            self.exercise, {str(self.question.id): "la sortie vaut 1"}
        )

        self.assertEqual(response.status_code, 503)
        self.assertFalse(Result.objects.filter(activity=self.exercise).exists())

    def test_a_blank_written_answer_is_refused_without_calling_the_model(self):
        with patch("apps.learning.views.quiz.score_written_answer") as scorer:
            response = self.submit(self.exercise, {str(self.question.id): "   "})

        self.assertEqual(response.status_code, 400)
        scorer.assert_not_called()
        self.assertFalse(Result.objects.filter(activity=self.exercise).exists())

    def test_an_oversized_written_answer_is_refused_without_calling_the_model(self):
        with patch("apps.learning.views.quiz.score_written_answer") as scorer:
            response = self.submit(
                self.exercise,
                {str(self.question.id): "x" * (MAX_WRITTEN_ANSWER_LENGTH + 1)},
            )

        self.assertEqual(response.status_code, 400)
        self.assertIn(str(MAX_WRITTEN_ANSWER_LENGTH), response.json()["message"])
        scorer.assert_not_called()
        self.assertFalse(Result.objects.filter(activity=self.exercise).exists())

    def test_an_answer_at_the_size_limit_is_accepted(self):
        with patch(
            "apps.learning.views.quiz.score_written_answer",
            return_value=(1.0, "Bien"),
        ) as scorer:
            response = self.submit(
                self.exercise,
                {str(self.question.id): "x" * MAX_WRITTEN_ANSWER_LENGTH},
            )

        self.assertEqual(response.status_code, 200)
        scorer.assert_called_once()

    def test_a_second_written_submission_inside_the_cooldown_is_refused(self):
        with patch(
            "apps.learning.views.quiz.score_written_answer",
            return_value=(1.0, "Bien"),
        ):
            first = self.submit(
                self.exercise, {str(self.question.id): "la sortie vaut 1"}
            )
            second = self.submit(
                self.exercise, {str(self.question.id): "la sortie vaut 1"}
            )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 429)
        self.assertIn("Patiente", second.json()["message"])
        self.assertEqual(Result.objects.filter(activity=self.exercise).count(), 1)

    def test_a_written_submission_after_the_cooldown_is_accepted(self):
        with patch(
            "apps.learning.views.quiz.score_written_answer",
            return_value=(1.0, "Bien"),
        ):
            self.submit(self.exercise, {str(self.question.id): "la sortie vaut 1"})
            cache.set(
                WRITTEN_GRADING_CACHE_KEY.format(self.student.pk),
                timezone.now() - timedelta(seconds=31),
                timeout=WRITTEN_GRADING_COOLDOWN_SECONDS,
            )
            second = self.submit(
                self.exercise, {str(self.question.id): "la sortie vaut 1"}
            )

        self.assertEqual(second.status_code, 200)
        self.assertEqual(Result.objects.filter(activity=self.exercise).count(), 2)

    def test_failed_written_submissions_share_the_cooldown(self):
        with patch(
            "apps.learning.views.quiz.score_written_answer",
            side_effect=WrittenAnswerError("indisponible"),
        ) as scorer:
            responses = [
                self.submit(
                    self.exercise, {str(self.question.id): "la sortie vaut 1"}
                )
                for _ in range(3)
            ]

        self.assertEqual(responses[0].status_code, 503)
        self.assertEqual(
            [response.status_code for response in responses[1:]],
            [429, 429],
        )
        scorer.assert_called_once()


class QuizAccessTests(QuizApiMixin, RevisetechTestCase):
    def test_student_cannot_submit_a_draft_quiz(self):
        """Report 2.3: the API does not apply the access rules of the quiz page."""
        draft = self.make_sequence(status="DRAFT")
        quiz = self.make_quiz(self.make_session(draft))
        self.login(self.student)
        response = self.submit(quiz, self.answers(quiz))
        self.assertEqual(Result.objects.count(), 0)
        self.assertIn(response.status_code, (403, 404))

    def test_student_cannot_submit_a_quiz_of_another_class(self):
        """Report 2.3: a student outside the class can record a result."""
        _, _, quiz = self.make_published_quiz()
        self.login(self.outsider)
        self.submit(quiz, self.answers(quiz))
        self.assertEqual(Result.objects.count(), 0)

    def test_the_author_cannot_submit_a_draft_quiz(self):
        """Report 3.5: a draft quiz is not recorded under its author's name."""
        draft = self.make_sequence(status="DRAFT")
        quiz = self.make_quiz(self.make_session(draft))

        self.login(self.designer)
        response = self.client.post(
            reverse("api_submit_quiz", args=[quiz.id]),
            data=json.dumps({"answers": {}}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Result.objects.filter(student=self.designer).exists())

    def test_an_enrolled_teacher_cannot_submit_a_quiz(self):
        """Report 3.5: a teacher enrolled in a class does not sign a result."""
        _, _, quiz = self.make_published_quiz()
        self.classe.students.add(self.teacher)

        self.login(self.teacher)
        response = self.client.post(
            reverse("api_submit_quiz", args=[quiz.id]),
            data=json.dumps({"answers": self.answers(quiz)}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Result.objects.filter(student=self.teacher).exists())

    def test_an_enrolled_administrator_cannot_submit_a_quiz(self):
        _, _, quiz = self.make_published_quiz()
        self.classe.students.add(self.admin)

        self.login(self.admin)
        response = self.client.post(
            reverse("api_submit_quiz", args=[quiz.id]),
            data=json.dumps({"answers": self.answers(quiz)}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Result.objects.filter(student=self.admin).exists())

    def test_invalid_json_is_refused_with_a_clean_message(self):
        _, _, quiz = self.make_published_quiz()
        self.login(self.student)

        response = self.client.post(
            reverse("api_submit_quiz", args=[quiz.id]),
            data="{json invalide",
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json(),
            {"status": "error", "message": "Le quiz n'a pas pu être lu."},
        )
        self.assertFalse(Result.objects.exists())

    def test_a_non_dict_payload_is_treated_as_an_empty_submission(self):
        _, _, quiz = self.make_published_quiz()
        self.login(self.student)

        response = self.client.post(
            reverse("api_submit_quiz", args=[quiz.id]),
            data=json.dumps(["pas", "un", "objet"]),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["message"],
            "Réponds à au moins une question avant d'envoyer le quiz.",
        )
        self.assertFalse(Result.objects.exists())

    def test_a_malformed_choice_answer_is_refused_with_a_clean_400(self):
        _, _, quiz = self.make_published_quiz()
        self.login(self.student)
        question = quiz.questions.first()

        for malformed in (["choix"], {"id": 1}):
            with self.subTest(answer=malformed):
                response = self.submit(quiz, {str(question.id): malformed})
                self.assertEqual(response.status_code, 400)
                self.assertFalse(Result.objects.exists())

    def test_an_unknown_activity_returns_404(self):
        self.login(self.student)

        response = self.client.post(
            reverse("api_submit_quiz", args=[9999]),
            data=json.dumps({"answers": {}}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 404)

    def test_an_unexpected_error_is_not_masked_as_a_bad_request(self):
        _, _, quiz = self.make_published_quiz()
        self.login(self.student)

        with patch(
            "apps.learning.views.quiz.Result.objects.create",
            side_effect=RuntimeError("panne"),
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    reverse("api_submit_quiz", args=[quiz.id]),
                    data=json.dumps({"answers": self.answers(quiz)}),
                    content_type="application/json",
                )

    def test_error_response_does_not_leak_python_messages(self):
        """Report 2.3: the raw exception message is returned to the browser."""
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
        self.make_quiz(self.session, title="Second quiz")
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

