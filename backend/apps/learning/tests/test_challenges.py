"""Student space: home, quiz grading API, badges."""
import json

from django.urls import reverse

from apps.classroom.models import (
    ActivitySelection,
)
from apps.learning.models import (
    Result,
    WhiteboardSubmission,
)
from apps.learning.scoring import (
    sequence_progress,
)
from apps.pedagogy.models import Activity, SessionActivity
from apps.testing import RevisetechTestCase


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
            "type": "excalidraw",
            "version": 2,
            "elements": [
                {
                    "id": "shape-1",
                    "type": "rectangle",
                    "isDeleted": False,
                }
            ],
            "appState": {},
            "files": {},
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
            data=json.dumps({
                "snapshot": {
                    "type": "excalidraw",
                    "version": 2,
                    "elements": [],
                    "appState": {},
                    "files": {},
                }
            }),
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

