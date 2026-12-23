"""Espace élève : accueil, correction des quiz par l'API, badges."""
import json

from django.urls import reverse

from apps.learning.models import (
    Result,
)
from apps.testing import RevisetechTestCase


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

