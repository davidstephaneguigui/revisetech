"""Espace élève : accueil, correction des quiz par l'API, badges."""

from django.urls import reverse

from apps.classroom.models import (
    ActivitySelection,
    SessionCompletion,
)
from apps.learning.models import (
    Result,
)
from apps.learning.scoring import (
    activity_points,
    progress_band,
    scorable_activities,
    sequence_progress,
)
from apps.pedagogy.models import Activity, SessionActivity
from apps.testing import RevisetechTestCase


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
