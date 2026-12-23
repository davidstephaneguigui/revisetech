"""Espace élève : accueil, correction des quiz par l'API, badges."""
import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.sessions.middleware import SessionMiddleware
from django.test import RequestFactory, override_settings
from django.urls import reverse
from django.utils import timezone
from openai import OpenAIError

from ai_services.services import (
    DEEPSEEK_TIMEOUT_SECONDS,
    MAX_WRITTEN_ANSWER_LENGTH,
    DeepSeekService,
    WrittenAnswerError,
    score_written_answer,
)
from apps.classroom.models import (
    ActivitySelection,
    SessionCompletion,
    Suggestion,
    SuggestionRead,
)
from apps.learning.models import (
    Badge,
    Result,
    StudentSequencePlan,
    StudentSessionPlan,
    WhiteboardSubmission,
)
from apps.learning.preview import (
    clear_preview,
    is_catalogue,
    resolve_subject,
    set_catalogue,
    set_preview,
)
from apps.learning.scoring import (
    activity_points,
    progress_band,
    scorable_activities,
    sequence_progress,
)
from apps.learning.serializers import QuizSerializer
from apps.pedagogy.models import Activity, Question, SessionActivity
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
            response.json(),
            {"status": "success", "score": 4, "max_score": 4, "feedback": []},
        )

    def test_a_choice_quiz_returns_no_feedback(self):
        response = self.submit(self.quiz, self.answers(self.quiz))

        self.assertEqual(response.json()["feedback"], [])

    def test_score_counts_only_correct_answers(self):
        response = self.submit(self.quiz, self.answers(self.quiz, correct=1))
        self.assertEqual(response.json()["score"], 1)

    def test_missing_answers_count_as_wrong(self):
        first = self.quiz.questions.first()
        wrong = first.choices.get(is_correct=False)

        response = self.submit(self.quiz, {str(first.id): wrong.id})

        self.assertEqual(response.json()["score"], 0)
        self.assertEqual(response.json()["max_score"], 4)

    def test_choice_from_another_question_is_ignored(self):
        first, second = list(self.quiz.questions.all())[:2]
        foreign_choice = second.choices.get(is_correct=True)
        wrong = second.choices.get(is_correct=False)

        response = self.submit(
            self.quiz,
            {str(first.id): foreign_choice.id, str(second.id): wrong.id},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["score"], 0)

    def test_an_empty_submission_is_refused(self):
        response = self.submit(self.quiz, {})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json(),
            {
                "status": "error",
                "message": "Réponds à au moins une question avant d'envoyer le quiz.",
            },
        )
        self.assertEqual(Result.objects.count(), 0)

    def test_a_choice_from_another_question_alone_is_refused(self):
        first, second = list(self.quiz.questions.all())[:2]
        foreign_choice = second.choices.get(is_correct=True)

        response = self.submit(self.quiz, {str(first.id): foreign_choice.id})

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Result.objects.exists())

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


class OrderWordsQuizTests(QuizApiMixin, RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence, self.session, _ = self.make_published_quiz()
        self.quiz = Activity.objects.create(
            title="Remets la phrase",
            activity_type="QUIZ",
        )
        self.quiz.sessions.add(self.session)
        SessionActivity.objects.filter(
            session=self.session,
            activity=self.quiz,
        ).update(is_validated=True)
        ActivitySelection.objects.get_or_create(
            classe=self.classe,
            activity=self.quiz,
            defaults={"is_used": True},
        )
        self.words = ["le", "chat", "dort"]
        self.question = Question.objects.create(
            activity=self.quiz,
            text="Remets les mots dans le bon ordre.",
            order=1,
            question_type="ORDER_WORDS",
            payload={"words": self.words},
        )
        self.login(self.student)

    def test_the_api_returns_shuffled_items_without_the_answer(self):
        response = self.client.get(
            reverse("api_get_quiz", args=[self.quiz.id])
        )

        self.assertEqual(response.status_code, 200)
        question = response.json()["questions"][0]
        self.assertEqual(sorted(question["items"]), sorted(self.words))
        self.assertNotEqual(question["items"], self.words)
        self.assertNotIn("payload", question)

    def test_the_correct_order_gives_one_point(self):
        response = self.submit(
            self.quiz,
            {str(self.question.id): self.words},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["score"], 1)
        self.assertEqual(response.json()["max_score"], 1)

    def test_a_wrong_order_gives_zero(self):
        response = self.submit(
            self.quiz,
            {str(self.question.id): list(reversed(self.words))},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["score"], 0)
        self.assertEqual(response.json()["max_score"], 1)


class FillBlankQuizTests(QuizApiMixin, RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence, self.session, _ = self.make_published_quiz()
        self.quiz = Activity.objects.create(
            title="Texte à trous",
            activity_type="QUIZ",
        )
        self.quiz.sessions.add(self.session)
        SessionActivity.objects.filter(
            session=self.session,
            activity=self.quiz,
        ).update(is_validated=True)
        ActivitySelection.objects.get_or_create(
            classe=self.classe,
            activity=self.quiz,
            defaults={"is_used": True},
        )
        self.question = Question.objects.create(
            activity=self.quiz,
            text="Le ___ dort sur le ___.",
            order=1,
            question_type="FILL_BLANK",
            payload={"answers": ["chat", "canapé"]},
        )
        self.login(self.student)

    def test_the_api_exposes_the_blank_count_without_the_answers(self):
        response = self.client.get(
            reverse("api_get_quiz", args=[self.quiz.id])
        )

        self.assertEqual(response.status_code, 200)
        question = response.json()["questions"][0]
        self.assertEqual(question["blank_count"], 2)
        self.assertNotIn("answers", question)
        self.assertNotIn("payload", question)

    def test_the_correct_blanks_give_one_point(self):
        response = self.submit(
            self.quiz,
            {str(self.question.id): [" CHAT ", "Canapé"]},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["score"], 1)
        self.assertEqual(response.json()["max_score"], 1)

    def test_a_wrong_blank_gives_zero(self):
        response = self.submit(
            self.quiz,
            {str(self.question.id): ["chien", "canapé"]},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["score"], 0)
        self.assertEqual(response.json()["max_score"], 1)


class WrittenQuestionTests(RevisetechTestCase):
    def test_a_written_question_never_exposes_its_answer(self):
        _, _, quiz = self.make_published_quiz(questions=0)
        question = quiz.questions.create(
            text="Que fait une porte ET à deux entrées ?",
            question_type="WRITTEN",
            expected_answer="Sa sortie vaut 1 seulement si les deux entrées valent 1.",
            keywords="ET, porte logique, sortie",
        )

        payload = QuizSerializer(quiz).data

        served = payload["questions"][0]
        self.assertEqual(served["question_type"], "WRITTEN")
        self.assertNotIn("expected_answer", served)
        self.assertNotIn("keywords", served)
        self.assertNotIn(question.expected_answer, str(payload))


@override_settings(AI_WRITTEN_GRADING_ENABLED=True)
class WrittenAnswerScoringTests(RevisetechTestCase):
    class FakeService:
        def __init__(self, raw):
            self.raw = raw
            self.calls = []

        def complete(self, system, user, max_tokens=300):
            self.calls.append((system, user))
            return self.raw

    def setUp(self):
        super().setUp()
        _, _, self.quiz = self.make_published_quiz()

    def question(self):
        return Question.objects.create(
            activity=self.quiz,
            text="Que fait une porte ET à deux entrées ?",
            expected_answer="Sa sortie vaut 1 si les deux entrées valent 1.",
            keywords="ET, porte logique, sortie",
            question_type="WRITTEN",
        )

    def test_the_score_and_feedback_are_read_from_the_model_json(self):
        service = self.FakeService('{"score": 0.75, "feedback": "Presque."}')

        score, feedback = score_written_answer(
            self.question(), "ma réponse", service=service
        )

        self.assertEqual((score, feedback), (0.75, "Presque."))

    def test_the_message_carries_the_question_the_answer_and_the_keywords(self):
        service = self.FakeService('{"score": 1, "feedback": ""}')

        score_written_answer(self.question(), "la sortie vaut 1", service=service)

        _, user_message = service.calls[0]
        self.assertIn("porte ET", user_message)
        self.assertIn("deux entrées valent 1", user_message)
        self.assertIn("ET, porte logique, sortie", user_message)
        self.assertIn("la sortie vaut 1", user_message)

    def test_the_score_stays_between_zero_and_one(self):
        service = self.FakeService('{"score": 1.6, "feedback": ""}')

        score, _ = score_written_answer(self.question(), "x", service=service)

        self.assertEqual(score, 1.0)

    def test_a_malformed_answer_raises(self):
        service = self.FakeService("pas du JSON")

        with self.assertRaises(WrittenAnswerError):
            score_written_answer(self.question(), "x", service=service)

    def test_an_oversized_answer_is_refused_before_calling_the_model(self):
        service = self.FakeService('{"score": 1, "feedback": ""}')

        with self.assertRaises(WrittenAnswerError):
            score_written_answer(
                self.question(), "x" * (MAX_WRITTEN_ANSWER_LENGTH + 1), service=service
            )

        self.assertEqual(service.calls, [])

    def test_a_model_failure_becomes_a_written_answer_error(self):
        class FailingService:
            def complete(self, system, user, max_tokens=300):
                raise OpenAIError("panne")

        with self.assertRaises(WrittenAnswerError):
            score_written_answer(self.question(), "x", service=FailingService())

    @override_settings(DEEPSEEK_API_KEY="")
    def test_without_a_key_the_service_refuses_to_start(self):
        with self.assertRaises(WrittenAnswerError):
            DeepSeekService()

    @override_settings(DEEPSEEK_API_KEY="cle")
    def test_the_deepseek_client_call_is_bounded(self):
        with patch("ai_services.services.OpenAI") as client:
            DeepSeekService()

        client.assert_called_once_with(
            api_key="cle",
            base_url="https://api.deepseek.com",
            timeout=DEEPSEEK_TIMEOUT_SECONDS,
            max_retries=0,
        )

    @override_settings(AI_WRITTEN_GRADING_ENABLED=False)
    def test_the_model_is_not_called_when_grading_is_disabled(self):
        service = self.FakeService('{"score": 1, "feedback": ""}')

        with self.assertRaises(WrittenAnswerError):
            score_written_answer(
                self.question(), "ma réponse", service=service
            )

        self.assertEqual(service.calls, [])


@override_settings(AI_WRITTEN_GRADING_ENABLED=True)
class WrittenAnswerSubmissionTests(QuizApiMixin, RevisetechTestCase):
    def setUp(self):
        super().setUp()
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
            "apps.learning.views.views.score_written_answer",
            return_value=(0.75, "Bien"),
        ):
            response = self.submit(
                self.exercise, {str(self.question.id): "la sortie vaut 1"}
            )

        self.assertEqual(response.json()["score"], 1)
        self.assertEqual(response.json()["max_score"], 1)

    def test_the_model_feedback_is_returned_with_the_score(self):
        with patch(
            "apps.learning.views.views.score_written_answer",
            return_value=(0.75, "Bien, à préciser."),
        ):
            response = self.submit(
                self.exercise, {str(self.question.id): "la sortie vaut 1"}
            )

        self.assertEqual(
            response.json()["feedback"],
            [{"question_id": self.question.id, "feedback": "Bien, à préciser."}],
        )

    def test_an_empty_feedback_is_left_out(self):
        with patch(
            "apps.learning.views.views.score_written_answer",
            return_value=(1.0, "   "),
        ):
            response = self.submit(
                self.exercise, {str(self.question.id): "la sortie vaut 1"}
            )

        self.assertEqual(response.json()["feedback"], [])

    def test_without_a_corrector_the_exercise_is_not_recorded(self):
        with patch(
            "apps.learning.views.views.score_written_answer",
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
        with patch("apps.learning.views.views.score_written_answer") as scorer:
            response = self.submit(self.exercise, {str(self.question.id): "   "})

        self.assertEqual(response.status_code, 400)
        scorer.assert_not_called()
        self.assertFalse(Result.objects.filter(activity=self.exercise).exists())

    def test_an_oversized_written_answer_is_refused_without_calling_the_model(self):
        with patch("apps.learning.views.views.score_written_answer") as scorer:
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
            "apps.learning.views.views.score_written_answer",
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
            "apps.learning.views.views.score_written_answer",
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
            "apps.learning.views.views.score_written_answer",
            return_value=(1.0, "Bien"),
        ):
            self.submit(self.exercise, {str(self.question.id): "la sortie vaut 1"})
            Result.objects.filter(activity=self.exercise).update(
                date_attempt=timezone.now() - timedelta(seconds=31)
            )
            second = self.submit(
                self.exercise, {str(self.question.id): "la sortie vaut 1"}
            )

        self.assertEqual(second.status_code, 200)
        self.assertEqual(Result.objects.filter(activity=self.exercise).count(), 2)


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

    def test_the_author_cannot_submit_a_draft_quiz(self):
        """Rapport 3.5 : un quiz en brouillon ne s'écrit pas au nom de son auteur."""
        draft = self.make_sequence(status="EN_COURS")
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
        """Rapport 3.5 : un enseignant inscrit dans une classe ne signe pas un résultat."""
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
            "apps.learning.views.views.Result.objects.create",
            side_effect=RuntimeError("panne"),
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    reverse("api_submit_quiz", args=[quiz.id]),
                    data=json.dumps({"answers": self.answers(quiz)}),
                    content_type="application/json",
                )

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

    def publish_activity(self, session, activity_type, title):
        activity = Activity.objects.create(
            title=title, activity_type=activity_type
        )
        activity.sessions.add(session)
        SessionActivity.objects.filter(
            session=session, activity=activity
        ).update(is_validated=True)
        ActivitySelection.objects.get_or_create(
            classe=self.classe, activity=activity, defaults={"is_used": True}
        )
        return activity

    def test_the_course_section_keeps_courses_and_practical_work(self):
        sequence, session, _ = self.make_published_quiz()
        course = self.publish_activity(session, "COURSE", "Cours")
        tp = self.publish_activity(session, "TP", "TP")
        self.publish_activity(session, "EXERCISE", "Exercice")
        self.login(self.student)

        response = self.client.get(
            reverse("api_student_sequence_activities", args=[sequence.id]),
            {"section": "cours"},
        )

        self.assertEqual(
            [item["id"] for item in response.json()], [course.id, tp.id]
        )

    def test_the_exercise_section_keeps_exercises_and_quizzes(self):
        sequence, session, quiz = self.make_published_quiz()
        exercise = self.publish_activity(session, "EXERCISE", "Exercice")
        self.publish_activity(session, "COURSE", "Cours")
        self.login(self.student)

        response = self.client.get(
            reverse("api_student_sequence_activities", args=[sequence.id]),
            {"section": "exercices"},
        )

        self.assertEqual(
            [item["id"] for item in response.json()], [exercise.id, quiz.id]
        )

    def test_whiteboards_appear_in_courses_and_practice_sections(self):
        sequence, session, _ = self.make_published_quiz()
        board = self.publish_activity(
            session, "WHITEBOARD", "Tableau blanc"
        )
        self.login(self.student)

        for section in ("cours", "exercices"):
            with self.subTest(section=section):
                response = self.client.get(
                    reverse(
                        "api_student_sequence_activities",
                        args=[sequence.id],
                    ),
                    {"section": section},
                )
                ids = [item["id"] for item in response.json()]
                self.assertIn(board.id, ids)

    def test_an_unknown_section_returns_nothing(self):
        sequence, session, _ = self.make_published_quiz()
        self.publish_activity(session, "EXERCISE", "Exercice")
        self.login(self.student)

        response = self.client.get(
            reverse("api_student_sequence_activities", args=[sequence.id]),
            {"section": "inconnue"},
        )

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

    def test_the_arena_serves_the_new_rubrics(self):
        """Defis, progression and the exercises tab survive a reload."""
        self.client.force_login(self.student)
        base = reverse("student_home")

        for path in ("defis/", "progression/", "classeur/?tab=exercices"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(f"{base}{path}").status_code, 200)

    def test_the_arena_sets_the_csrf_cookie(self):
        """The challenge quiz posts from React and needs the cookie."""
        self.client.force_login(self.student)

        response = self.client.get(reverse("student_home"))

        self.assertIn("csrftoken", response.cookies)

    def test_progression_api_works_without_any_result(self):
        """Return an empty progression instead of crashing for a new student."""
        self.make_published_quiz()
        self.client.force_login(self.student)

        response = self.client.get(reverse("api_student_score"))

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["quizzes_done"], 0)
        self.assertFalse(data["has_results"])
        self.assertEqual(data["percent"], 0)
        self.assertEqual(data["band"]["label"], "À découvrir")
        self.assertEqual(data["completed_sequences"], 0)
        self.assertEqual(data["total_sequences"], 1)
        self.assertEqual(data["badges"], [])

    def test_an_empty_submission_leaves_the_progression_untouched(self):
        _, _, quiz = self.make_published_quiz()
        self.client.force_login(self.student)

        refused = self.client.post(
            reverse("api_submit_quiz", args=[quiz.id]),
            data=json.dumps({"answers": {}}),
            content_type="application/json",
        )
        progression = self.client.get(reverse("api_student_score")).json()

        self.assertEqual(refused.status_code, 400)
        self.assertEqual(progression["quizzes_done"], 0)
        self.assertFalse(progression["has_results"])
        self.assertEqual(progression["percent"], 0)

    def test_progression_api_uses_the_best_attempt_per_quiz(self):
        """Count repeated attempts once and keep the best score."""
        _, _, quiz = self.make_published_quiz()
        self.client.force_login(self.student)
        Result.objects.create(student=self.student, activity=quiz, score=1, max_score=1)
        Result.objects.create(student=self.student, activity=quiz, score=0, max_score=1)

        response = self.client.get(reverse("api_student_score"))

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["quizzes_done"], 1)
        self.assertEqual(data["percent"], 100)
        self.assertEqual(data["credits_earned"], 1)
        self.assertEqual(data["band"]["label"], "Crédit acquis")
        self.assertEqual(data["total_sequences"], 1)


class PreviewRequestMixin:
    def make_request(self, user):
        request = RequestFactory().get("/eleve/")
        request.user = user
        SessionMiddleware(lambda r: None).process_request(request)
        return request


class PreviewSubjectTests(PreviewRequestMixin, RevisetechTestCase):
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


class CataloguePreviewTests(PreviewRequestMixin, RevisetechTestCase):
    def test_a_privileged_account_without_a_class_can_open_the_catalogue(self):
        request = self.make_request(self.regulator)
        set_catalogue(request)
        self.assertTrue(is_catalogue(request))

    def test_an_account_that_manages_a_class_cannot_open_the_catalogue(self):
        request = self.make_request(self.teacher)
        set_catalogue(request)
        self.assertFalse(is_catalogue(request))

    def test_a_student_without_a_class_cannot_open_the_catalogue(self):
        request = self.make_request(self.outsider)
        set_catalogue(request)
        self.assertFalse(is_catalogue(request))

    def test_the_catalogue_closes_when_the_account_gets_a_class(self):
        request = self.make_request(self.regulator)
        set_catalogue(request)
        self.classe.main_teacher = self.regulator
        self.classe.save()
        self.assertFalse(is_catalogue(request))

    def test_previewing_a_student_leaves_the_catalogue(self):
        request = self.make_request(self.regulator)
        set_catalogue(request)
        set_preview(request, self.student)
        self.assertFalse(is_catalogue(request))

    def test_clearing_the_preview_leaves_the_catalogue(self):
        request = self.make_request(self.regulator)
        set_catalogue(request)
        clear_preview(request)
        self.assertFalse(is_catalogue(request))


class CatalogueViewTests(RevisetechTestCase):
    def open_catalogue(self, user=None):
        self.login(user or self.regulator)
        return self.client.post(reverse("preview_catalogue"))

    def test_a_privileged_account_without_a_class_opens_the_arena(self):
        response = self.open_catalogue()
        self.assertRedirects(response, reverse("student_home"))
        response = self.client.get(reverse("student_home"))
        self.assertTemplateUsed(response, "learning/arena.html")
        self.assertEqual(response.context["student_data"]["username"], "catalogue")

    def test_a_teacher_cannot_activate_the_catalogue(self):
        self.login(self.teacher)
        response = self.client.post(reverse("preview_catalogue"))
        self.assertEqual(response.status_code, 403)

    def test_the_catalogue_lists_every_validated_sequence(self):
        self.make_published_quiz()
        self.make_sequence(status="VALIDEE", name="Séquence non assignée")
        self.make_sequence(status="EN_COURS", name="Brouillon")
        self.open_catalogue()
        response = self.client.get(reverse("api_student_sequences"))
        names = {row["name"] for row in response.json()}
        self.assertIn("Séquence non assignée", names)
        self.assertNotIn("Brouillon", names)

    def test_the_catalogue_hides_local_activities(self):
        seq, session, quiz = self.make_published_quiz()
        local = Activity.objects.create(
            title="Exercice local",
            activity_type="QUIZ",
            is_local=True,
            classe=self.classe,
        )
        local.sessions.add(session)
        SessionActivity.objects.filter(session=session, activity=local).update(
            is_validated=True
        )
        self.open_catalogue()
        response = self.client.get(
            reverse("api_student_sequence_activities", args=[seq.id])
        )
        titles = {row["title"] for row in response.json()}
        self.assertIn(quiz.title, titles)
        self.assertNotIn("Exercice local", titles)



    def test_the_catalogue_progression_is_empty(self):
        self.make_published_quiz()
        self.open_catalogue()
        response = self.client.get(reverse("api_student_score"))
        data = response.json()
        self.assertEqual(data["quizzes_done"], 0)
        self.assertFalse(data["has_results"])
        self.assertEqual(data["percent"], 0)
        self.assertEqual(data["band"]["label"], "À découvrir")
        self.assertEqual(data["completed_sequences"], 0)
        self.assertEqual(data["total_sequences"], 1)
        self.assertEqual(data["badges"], [])

    def test_the_catalogue_opens_a_validated_quiz(self):
        _, _, quiz = self.make_published_quiz()
        self.open_catalogue()
        response = self.client.get(reverse("api_get_quiz", args=[quiz.id]))
        self.assertEqual(response.status_code, 200)

    def test_the_catalogue_refuses_a_quiz_outside_the_reference(self):
        seq = self.make_sequence(status="EN_COURS")
        session = self.make_session(seq, is_validated=True)
        quiz = self.make_quiz(session, title="Brouillon")
        SessionActivity.objects.filter(session=session, activity=quiz).update(
            is_validated=True
        )
        self.open_catalogue()
        response = self.client.get(reverse("api_get_quiz", args=[quiz.id]))
        self.assertEqual(response.status_code, 403)

    def test_the_catalogue_cannot_submit_a_quiz(self):
        _, _, quiz = self.make_published_quiz()
        self.open_catalogue()
        response = self.client.post(
            reverse("api_submit_quiz", args=[quiz.id]),
            data=json.dumps({"answers": {}}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Result.objects.exists())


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

    def test_a_preview_cannot_reorder_the_programme(self):
        sequence, _, _ = self.make_published_quiz()
        self.login(self.teacher)
        self.client.post(reverse("preview_start", args=[self.student.id]))
        response = self.client.post(
            reverse("api_reorder_progression"),
            data=json.dumps({"sequences": [sequence.id]}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(StudentSequencePlan.objects.exists())

    def test_a_preview_cannot_postpone_a_sequence(self):
        sequence, _, _ = self.make_published_quiz()
        self.login(self.teacher)
        self.client.post(reverse("preview_start", args=[self.student.id]))
        response = self.client.post(
            reverse("api_postpone_sequence", args=[sequence.id]),
            data=json.dumps({"postponed": True}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(StudentSequencePlan.objects.exists())

    def test_a_preview_cannot_touch_the_session_order(self):
        sequence, session, _ = self.make_published_quiz()
        self.login(self.teacher)
        self.client.post(reverse("preview_start", args=[self.student.id]))
        reorder = self.client.post(
            reverse("api_reorder_sequence_sessions", args=[sequence.id]),
            data=json.dumps({"sessions": [session.id]}),
            content_type="application/json",
        )
        postpone = self.client.post(
            reverse("api_postpone_session", args=[session.id]),
            data=json.dumps({"postponed": True}),
            content_type="application/json",
        )
        self.assertEqual(reorder.status_code, 403)
        self.assertEqual(postpone.status_code, 403)
        self.assertFalse(StudentSessionPlan.objects.exists())


class ChallengeApiTests(RevisetechTestCase):
    def make_challenge(self, difficulty, **kwargs):
        sequence, session, quiz = self.make_published_quiz(**kwargs)
        quiz.is_challenge = True
        quiz.difficulty = difficulty
        quiz.save(update_fields=["is_challenge", "difficulty"])
        return sequence, session, quiz

    def test_the_api_lists_a_challenge_with_its_difficulty(self):
        sequence, _, quiz = self.make_challenge(1)
        self.login(self.student)

        response = self.client.get(reverse("api_student_challenges"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [{
            "id": quiz.id,
            "title": quiz.title,
            "objective": "",
            "difficulty": 1,
            "sequence_id": sequence.id,
            "sequence_name": sequence.name,
            "is_locked": False,
            "attempts": 0,
            "best_score": None,
            "max_score": None,
            "last_attempt_at": None,
        }])

    def test_a_plain_activity_is_not_listed(self):
        self.make_published_quiz()
        self.login(self.student)

        response = self.client.get(reverse("api_student_challenges"))

        self.assertEqual(response.json(), [])

    def test_a_two_star_challenge_waits_for_a_result_in_the_sequence(self):
        _, session, _ = self.make_challenge(2)
        self.login(self.student)

        payload = self.client.get(reverse("api_student_challenges")).json()
        self.assertTrue(payload[0]["is_locked"])

        warmup = Activity.objects.create(title="Cours", activity_type="COURSE")
        warmup.sessions.add(session)
        Result.objects.create(
            student=self.student, activity=warmup, score=1, max_score=1
        )

        payload = self.client.get(reverse("api_student_challenges")).json()
        self.assertFalse(payload[0]["is_locked"])

    def test_a_one_star_challenge_is_open_from_the_start(self):
        self.make_challenge(1)
        self.login(self.student)

        payload = self.client.get(reverse("api_student_challenges")).json()

        self.assertFalse(payload[0]["is_locked"])

    def test_a_challenge_outside_the_class_is_hidden(self):
        self.make_challenge(1, assign=False)
        self.login(self.student)

        response = self.client.get(reverse("api_student_challenges"))

        self.assertEqual(response.json(), [])

    def start_sequence(self, session):
        warmup = Activity.objects.create(title="Cours", activity_type="COURSE")
        warmup.sessions.add(session)
        Result.objects.create(
            student=self.student, activity=warmup, score=1, max_score=1
        )

    def test_a_locked_challenge_cannot_be_read(self):
        _, _, quiz = self.make_challenge(2)
        self.login(self.student)

        response = self.client.get(reverse("api_get_quiz", args=[quiz.id]))

        self.assertEqual(response.status_code, 403)

    def test_a_locked_challenge_cannot_be_submitted(self):
        _, _, quiz = self.make_challenge(2)
        self.login(self.student)

        response = self.client.post(
            reverse("api_submit_quiz", args=[quiz.id]),
            data=json.dumps({"answers": {}}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Result.objects.filter(student=self.student).exists())

    def test_a_started_sequence_opens_the_challenge(self):
        _, session, quiz = self.make_challenge(2)
        self.login(self.student)
        self.start_sequence(session)

        read = self.client.get(reverse("api_get_quiz", args=[quiz.id]))
        sent = self.client.post(
            reverse("api_submit_quiz", args=[quiz.id]),
            data=json.dumps({"answers": self.answers(quiz)}),
            content_type="application/json",
        )

        self.assertEqual(read.status_code, 200)
        self.assertEqual(sent.status_code, 200)
        self.assertTrue(
            Result.objects.filter(student=self.student, activity=quiz).exists()
        )

    def test_an_empty_submission_does_not_open_the_challenge(self):
        _, session, _ = self.make_challenge(2)
        warmup = self.make_quiz(session, title="Échauffement")
        SessionActivity.objects.filter(
            session=session, activity=warmup
        ).update(is_validated=True)
        ActivitySelection.objects.get_or_create(
            classe=self.classe, activity=warmup, defaults={"is_used": True}
        )
        self.login(self.student)

        refused = self.client.post(
            reverse("api_submit_quiz", args=[warmup.id]),
            data=json.dumps({"answers": {}}),
            content_type="application/json",
        )
        payload = self.client.get(reverse("api_student_challenges")).json()

        self.assertEqual(refused.status_code, 400)
        self.assertTrue(payload[0]["is_locked"])

    def test_a_one_star_challenge_is_readable_from_the_start(self):
        _, _, quiz = self.make_challenge(1)
        self.login(self.student)

        response = self.client.get(reverse("api_get_quiz", args=[quiz.id]))

        self.assertEqual(response.status_code, 200)

    def test_the_list_reports_the_attempts_and_the_best_score(self):
        _, _, quiz = self.make_challenge(1)
        Result.objects.create(student=self.student, activity=quiz, score=1, max_score=4)
        Result.objects.create(student=self.student, activity=quiz, score=3, max_score=4)
        self.login(self.student)

        payload = self.client.get(reverse("api_student_challenges")).json()

        self.assertEqual(payload[0]["attempts"], 2)
        self.assertEqual(payload[0]["best_score"], 3)
        self.assertEqual(payload[0]["max_score"], 4)
        self.assertIsNotNone(payload[0]["last_attempt_at"])

    def test_the_attempts_endpoint_lists_the_newest_first(self):
        _, _, quiz = self.make_challenge(1)
        Result.objects.create(student=self.student, activity=quiz, score=1, max_score=4)
        Result.objects.create(student=self.student, activity=quiz, score=3, max_score=4)
        self.login(self.student)

        payload = self.client.get(
            reverse("api_student_challenge_attempts", args=[quiz.id])
        ).json()

        self.assertEqual([attempt["score"] for attempt in payload], [3, 1])
        self.assertEqual(payload[0]["max_score"], 4)

    def test_the_attempts_of_a_locked_challenge_are_hidden(self):
        _, _, quiz = self.make_challenge(2)
        self.login(self.student)

        response = self.client.get(
            reverse("api_student_challenge_attempts", args=[quiz.id])
        )

        self.assertEqual(response.status_code, 403)

    def test_the_attempts_of_a_plain_activity_are_not_served(self):
        _, _, quiz = self.make_published_quiz()
        self.login(self.student)

        response = self.client.get(
            reverse("api_student_challenge_attempts", args=[quiz.id])
        )

        self.assertEqual(response.status_code, 404)


class WhiteboardTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence, self.session, self.quiz = self.make_published_quiz()
        self.whiteboard = Activity.objects.create(
            title="Tableau de test",
            activity_type="WHITEBOARD",
        )
        self.whiteboard.sessions.add(self.session)
        SessionActivity.objects.filter(
            session=self.session,
            activity=self.whiteboard,
        ).update(is_validated=True)
        ActivitySelection.objects.get_or_create(
            classe=self.classe,
            activity=self.whiteboard,
            defaults={"is_used": True},
        )
        self.login(self.student)

    def snapshot(self):
        return {
            "document": {
                "store": {
                    "shape:1": {"typeName": "shape", "type": "geo"}
                }
            }
        }

    def test_get_returns_an_empty_whiteboard_before_submission(self):
        response = self.client.get(
            reverse("api_get_whiteboard", args=[self.whiteboard.id])
        )

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["snapshot"])
        self.assertFalse(response.json()["submitted"])

    def test_submit_saves_the_snapshot_and_creates_a_result(self):
        snapshot = self.snapshot()
        response = self.client.post(
            reverse("api_submit_whiteboard", args=[self.whiteboard.id]),
            data=json.dumps({"snapshot": snapshot}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "success")
        submission = WhiteboardSubmission.objects.get(
            student=self.student,
            activity=self.whiteboard,
        )
        self.assertEqual(submission.snapshot, snapshot)
        result = Result.objects.get(
            student=self.student,
            activity=self.whiteboard,
        )
        self.assertEqual((result.score, result.max_score), (1, 1))

        loaded = self.client.get(
            reverse("api_get_whiteboard", args=[self.whiteboard.id])
        )
        self.assertTrue(loaded.json()["submitted"])
        self.assertEqual(loaded.json()["snapshot"], snapshot)
        self.assertEqual(
            sequence_progress(self.student, self.sequence)["points_earned"],
            50,
        )

    def test_submit_refuses_an_empty_whiteboard(self):
        response = self.client.post(
            reverse("api_submit_whiteboard", args=[self.whiteboard.id]),
            data=json.dumps({"snapshot": {"document": {"store": {}}}}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(WhiteboardSubmission.objects.exists())
        self.assertFalse(
            Result.objects.filter(
                student=self.student,
                activity=self.whiteboard,
            ).exists()
        )

    def test_a_non_whiteboard_activity_is_not_served(self):
        read = self.client.get(
            reverse("api_get_whiteboard", args=[self.quiz.id])
        )
        submit = self.client.post(
            reverse("api_submit_whiteboard", args=[self.quiz.id]),
            data=json.dumps({"snapshot": self.snapshot()}),
            content_type="application/json",
        )

        self.assertEqual(read.status_code, 404)
        self.assertEqual(submit.status_code, 404)


class StudentProgramTests(RevisetechTestCase):
    def publish(self, name, chapter=None):
        sequence = self.make_sequence(
            status="VALIDEE", name=name, chapter=chapter or self.chapter
        )
        self.classe.sequences.add(sequence)
        return sequence

    def reorder(self, sequence_ids):
        return self.client.post(
            reverse("api_reorder_progression"),
            data=json.dumps({"sequences": sequence_ids}),
            content_type="application/json",
        )

    def postpone(self, sequence, postponed=True):
        return self.client.post(
            reverse("api_postpone_sequence", args=[sequence.id]),
            data=json.dumps({"postponed": postponed}),
            content_type="application/json",
        )

    def program(self):
        return self.client.get(reverse("api_student_progression")).json()

    def test_the_programme_is_listed_in_the_default_order(self):
        self.publish("Beta")
        self.publish("Alpha")
        self.login(self.student)

        payload = self.program()

        self.assertEqual([item["name"] for item in payload], ["Alpha", "Beta"])
        self.assertEqual([item["position"] for item in payload], [0, 0])
        self.assertFalse(any(item["is_postponed"] for item in payload))

    def test_reordering_stores_the_student_order(self):
        alpha = self.publish("Alpha")
        beta = self.publish("Beta")
        self.login(self.student)

        response = self.reorder([beta.id, alpha.id])
        payload = self.program()

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["name"] for item in payload], ["Beta", "Alpha"])
        self.assertEqual([item["position"] for item in payload], [1, 2])

    def test_an_incomplete_order_is_refused(self):
        alpha = self.publish("Alpha")
        self.publish("Beta")
        self.login(self.student)

        response = self.reorder([alpha.id])

        self.assertEqual(response.status_code, 400)

    def test_a_postponed_sequence_goes_to_the_waiting_list(self):
        self.publish("Alpha")
        beta = self.publish("Beta")
        self.publish("Gamma")
        self.login(self.student)

        self.postpone(beta)
        payload = self.program()

        self.assertEqual(
            [item["name"] for item in payload], ["Alpha", "Gamma", "Beta"]
        )
        self.assertTrue(payload[-1]["is_postponed"])

    def test_bringing_a_sequence_back_puts_it_last(self):
        alpha = self.publish("Alpha")
        self.publish("Beta")
        self.login(self.student)

        self.postpone(alpha)
        self.postpone(alpha, postponed=False)
        payload = self.program()

        self.assertEqual([item["name"] for item in payload], ["Beta", "Alpha"])
        self.assertFalse(any(item["is_postponed"] for item in payload))

    def test_the_order_belongs_to_the_student(self):
        alpha = self.publish("Alpha")
        beta = self.publish("Beta")
        self.classe.students.add(self.outsider)
        self.login(self.student)
        self.reorder([beta.id, alpha.id])

        self.login(self.outsider)
        payload = self.program()

        self.assertEqual([item["name"] for item in payload], ["Alpha", "Beta"])

    def test_a_sequence_outside_the_class_cannot_be_postponed(self):
        sequence = self.make_sequence(status="VALIDEE", name="Hors classe")
        self.login(self.student)

        response = self.postpone(sequence)

        self.assertEqual(response.status_code, 404)

    def test_the_notebook_follows_the_student_order(self):
        alpha = self.publish("Alpha")
        beta = self.publish("Beta")
        self.login(self.student)
        self.reorder([beta.id, alpha.id])

        payload = self.client.get(reverse("api_student_sequences")).json()

        self.assertEqual([item["name"] for item in payload], ["Beta", "Alpha"])

    def test_a_postponed_sequence_leaves_the_notebook(self):
        alpha = self.publish("Alpha")
        self.publish("Beta")
        self.login(self.student)
        self.postpone(alpha)

        payload = self.client.get(reverse("api_student_sequences")).json()

        self.assertEqual([item["name"] for item in payload], ["Beta"])

    def test_a_locked_sequence_cannot_be_reordered_or_postponed(self):
        alpha = self.publish("Alpha")
        beta = self.publish("Beta")
        self.classe.locked_sequences.add(alpha)
        self.login(self.student)

        moved = self.reorder([beta.id, alpha.id])
        postponed = self.postpone(alpha)
        payload = {item["name"]: item for item in self.program()}

        self.assertEqual(moved.status_code, 403)
        self.assertEqual(postponed.status_code, 403)
        self.assertTrue(payload["Alpha"]["is_locked"])
        self.assertFalse(payload["Beta"]["is_locked"])

    def test_the_programme_default_order_uses_the_regulator_rank(self):
        alpha = self.publish("Alpha")
        beta = self.publish("Beta")
        alpha.program_rank = 2
        alpha.save(update_fields=["program_rank"])
        beta.program_rank = 1
        beta.save(update_fields=["program_rank"])
        self.login(self.student)

        payload = self.program()

        self.assertEqual(
            [item["name"] for item in payload],
            ["Beta", "Alpha"],
        )


class StudentSessionPlanTests(RevisetechTestCase):
    def publish(self, name, session_names=("Séance 1", "Séance 2")):
        sequence = self.make_sequence(status="VALIDEE", name=name)
        self.classe.sequences.add(sequence)
        sessions = []
        for order, session_name in enumerate(session_names, start=1):
            session = self.make_session(
                sequence, order=order, name=session_name, is_validated=True
            )
            SessionCompletion.objects.get_or_create(
                classe=self.classe, session=session, defaults={"is_included": True}
            )
            sessions.append(session)
        return sequence, sessions

    def sessions(self, sequence):
        return self.client.get(
            reverse("api_student_sequence_sessions", args=[sequence.id])
        ).json()

    def reorder(self, sequence, session_ids):
        return self.client.post(
            reverse("api_reorder_sequence_sessions", args=[sequence.id]),
            data=json.dumps({"sessions": session_ids}),
            content_type="application/json",
        )

    def postpone(self, session, postponed=True):
        return self.client.post(
            reverse("api_postpone_session", args=[session.id]),
            data=json.dumps({"postponed": postponed}),
            content_type="application/json",
        )

    def test_the_sessions_follow_the_designer_order_by_default(self):
        sequence, _ = self.publish("Séquence")
        self.login(self.student)

        payload = self.sessions(sequence)

        self.assertEqual(
            [item["name"] for item in payload], ["Séance 1", "Séance 2"]
        )
        self.assertEqual([item["position"] for item in payload], [0, 0])
        self.assertFalse(any(item["is_postponed"] for item in payload))

    def test_reordering_stores_the_student_order(self):
        sequence, (first, second) = self.publish("Séquence")
        self.login(self.student)

        response = self.reorder(sequence, [second.id, first.id])
        payload = self.sessions(sequence)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["name"] for item in payload], ["Séance 2", "Séance 1"]
        )
        self.assertEqual([item["position"] for item in payload], [1, 2])

    def test_an_incomplete_order_is_refused(self):
        sequence, (first, _) = self.publish("Séquence")
        self.login(self.student)

        response = self.reorder(sequence, [first.id])

        self.assertEqual(response.status_code, 400)

    def test_a_postponed_session_goes_to_the_waiting_list(self):
        sequence, (first, _) = self.publish("Séquence")
        self.login(self.student)

        self.postpone(first)
        payload = self.sessions(sequence)

        self.assertEqual(
            [item["name"] for item in payload], ["Séance 2", "Séance 1"]
        )
        self.assertTrue(payload[-1]["is_postponed"])

    def test_bringing_a_session_back_puts_it_last(self):
        sequence, (first, _) = self.publish("Séquence")
        self.login(self.student)

        self.postpone(first)
        self.postpone(first, postponed=False)
        payload = self.sessions(sequence)

        self.assertEqual(
            [item["name"] for item in payload], ["Séance 2", "Séance 1"]
        )
        self.assertFalse(any(item["is_postponed"] for item in payload))

    def test_the_session_order_belongs_to_the_student(self):
        sequence, (first, second) = self.publish("Séquence")
        self.classe.students.add(self.outsider)
        self.login(self.student)
        self.reorder(sequence, [second.id, first.id])

        self.login(self.outsider)
        payload = self.sessions(sequence)

        self.assertEqual(
            [item["name"] for item in payload], ["Séance 1", "Séance 2"]
        )

    def test_a_session_of_another_class_cannot_be_postponed(self):
        sequence = self.make_sequence(status="VALIDEE", name="Hors classe")
        session = self.make_session(sequence, name="Séance cachée")
        self.login(self.student)

        response = self.postpone(session)

        self.assertEqual(response.status_code, 404)

    def test_a_session_excluded_from_the_class_is_not_listed(self):
        sequence, (_, second) = self.publish("Séquence")
        SessionCompletion.objects.filter(
            classe=self.classe, session=second
        ).update(is_included=False)
        self.login(self.student)

        payload = self.sessions(sequence)

        self.assertEqual([item["name"] for item in payload], ["Séance 1"])

    def test_a_non_movable_session_keeps_its_position(self):
        sequence, (first, second) = self.publish("Séquence")
        first.is_movable = False
        first.save(update_fields=["is_movable"])
        self.login(self.student)

        response = self.reorder(sequence, [second.id, first.id])
        payload = self.sessions(sequence)

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            [item["name"] for item in payload], ["Séance 1", "Séance 2"]
        )
        self.assertFalse(payload[0]["is_movable"])

    def test_a_non_postponable_session_cannot_be_postponed(self):
        sequence, (first, _) = self.publish("Séquence")
        first.is_postponable = False
        first.save(update_fields=["is_postponable"])
        self.login(self.student)

        response = self.postpone(first)
        payload = self.sessions(sequence)

        self.assertEqual(response.status_code, 403)
        self.assertFalse(any(item["is_postponed"] for item in payload))
        self.assertFalse(payload[0]["is_postponable"])

    def test_a_teacher_locked_session_cannot_be_moved_or_postponed(self):
        sequence, (first, second) = self.publish("Séquence")
        SessionCompletion.objects.filter(
            classe=self.classe, session=first
        ).update(is_locked=True)
        self.login(self.student)

        moved = self.reorder(sequence, [second.id, first.id])
        postponed = self.postpone(first)
        payload = self.sessions(sequence)

        self.assertEqual(moved.status_code, 403)
        self.assertEqual(postponed.status_code, 403)
        self.assertTrue(payload[0]["is_locked"])

    def test_a_locked_sequence_locks_its_sessions(self):
        sequence, (first, second) = self.publish("Séquence")
        self.classe.locked_sequences.add(sequence)
        self.login(self.student)

        moved = self.reorder(sequence, [second.id, first.id])
        postponed = self.postpone(first)
        payload = self.sessions(sequence)

        self.assertEqual(moved.status_code, 403)
        self.assertEqual(postponed.status_code, 403)
        self.assertTrue(all(item["is_locked"] for item in payload))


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


class SequenceVersionBannerTests(RevisetechTestCase):
    def test_a_submitted_sequence_is_flagged_as_a_test_version(self):
        sequence = self.make_sequence(
            status="SOUMISE", creator=self.teacher, name="Version test"
        )
        self.classe.sequences.add(sequence)
        self.login(self.student)

        sequences = self.client.get(reverse("api_student_sequences")).json()
        programme = self.client.get(reverse("api_student_progression")).json()

        self.assertEqual([item["id"] for item in sequences], [sequence.id])
        self.assertTrue(sequences[0]["is_test"])
        self.assertTrue(programme[0]["is_test"])

    def test_a_validated_sequence_is_not_flagged_as_a_test_version(self):
        sequence, _, _ = self.make_published_quiz()
        self.login(self.student)

        sequences = self.client.get(reverse("api_student_sequences")).json()
        programme = self.client.get(reverse("api_student_progression")).json()

        self.assertFalse(sequences[0]["is_test"])
        self.assertFalse(programme[0]["is_test"])


class ScoringTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(
            status="VALIDEE",
            points=100,
            credits=1,
            challenge_level3_points=5,
        )
        self.session = self.make_session(self.sequence, order=1)

    def attach(self, **fields):
        activity = Activity.objects.create(**fields)
        activity.sessions.add(self.session)
        return activity

    def test_activity_points_by_type_and_challenge_difficulty(self):
        quiz = self.attach(title="Quiz", activity_type="QUIZ")
        exercise = self.attach(title="Exercice", activity_type="EXERCISE")
        course = self.attach(title="Cours", activity_type="COURSE")
        challenge1 = self.attach(
            title="Défi 1", activity_type="QUIZ",
            is_challenge=True, difficulty=1,
        )
        challenge2 = self.attach(
            title="Défi 2", activity_type="QUIZ",
            is_challenge=True, difficulty=2,
        )
        challenge3 = self.attach(
            title="Défi 3", activity_type="QUIZ",
            is_challenge=True, difficulty=3,
        )

        self.assertEqual(activity_points(quiz, self.sequence), 1)
        self.assertEqual(activity_points(exercise, self.sequence), 1)
        self.assertEqual(activity_points(course, self.sequence), 0)
        self.assertEqual(activity_points(challenge1, self.sequence), 1)
        self.assertEqual(activity_points(challenge2, self.sequence), 2)
        self.assertEqual(activity_points(challenge3, self.sequence), 5)

    def test_scorable_activities_keep_quizzes_exercises_and_challenges(self):
        quiz = self.attach(title="Quiz", activity_type="QUIZ")
        exercise = self.attach(title="Exercice", activity_type="EXERCISE")
        challenge = self.attach(
            title="Défi", activity_type="QUIZ",
            is_challenge=True, difficulty=2,
        )
        course = self.attach(title="Cours", activity_type="COURSE")
        tp = self.attach(title="TP", activity_type="TP")

        activities = set(scorable_activities(self.sequence))

        self.assertIn(quiz, activities)
        self.assertIn(exercise, activities)
        self.assertIn(challenge, activities)
        self.assertNotIn(course, activities)
        self.assertNotIn(tp, activities)

    def test_progress_uses_best_attempts_and_weights(self):
        quiz = self.attach(title="Quiz", activity_type="QUIZ")
        challenge = self.attach(
            title="Défi 2", activity_type="QUIZ",
            is_challenge=True, difficulty=2,
        )
        Result.objects.create(
            student=self.student, activity=quiz, score=0, max_score=2
        )
        Result.objects.create(
            student=self.student, activity=quiz, score=1, max_score=2
        )
        Result.objects.create(
            student=self.student, activity=challenge, score=1, max_score=2
        )
        Result.objects.create(
            student=self.student, activity=challenge, score=2, max_score=2
        )

        progress = sequence_progress(self.student, self.sequence)

        self.assertEqual(progress["ratio"], 0.8333)
        self.assertEqual(progress["percent"], 83)
        self.assertEqual(progress["points_earned"], 83)
        self.assertEqual(progress["points_total"], 100)
        self.assertTrue(progress["credit_acquired"])
        self.assertEqual(progress["credits_earned"], 1)
        self.assertEqual(progress["band"]["label"], "Maîtrisé")
        self.assertEqual(progress["band"]["color"], "#198754")

    def test_progress_below_the_threshold_does_not_grant_a_credit(self):
        quiz = self.attach(title="Quiz", activity_type="QUIZ")
        Result.objects.create(
            student=self.student, activity=quiz, score=1, max_score=2
        )

        progress = sequence_progress(self.student, self.sequence)

        self.assertEqual(progress["percent"], 50)
        self.assertEqual(progress["points_earned"], 50)
        self.assertFalse(progress["credit_acquired"])
        self.assertEqual(progress["credits_earned"], 0)
        self.assertEqual(progress["band"]["label"], "Solide")
        self.assertEqual(progress["band"]["color"], "#ffc107")

    def test_a_sequence_without_scorable_activity_scores_zero(self):
        progress = sequence_progress(self.student, self.sequence)

        self.assertEqual(progress["percent"], 0)
        self.assertEqual(progress["points_earned"], 0)
        self.assertEqual(progress["credits_earned"], 0)
        self.assertFalse(progress["credit_acquired"])
        self.assertEqual(progress["band"]["label"], "À découvrir")

    def test_progress_band_thresholds(self):
        self.assertEqual(progress_band(0)["label"], "À découvrir")
        self.assertEqual(progress_band(0.25)["label"], "En route")
        self.assertEqual(progress_band(0.5)["label"], "Solide")
        self.assertEqual(progress_band(0.7)["label"], "Maîtrisé")
        self.assertEqual(progress_band(1)["label"], "Crédit acquis")