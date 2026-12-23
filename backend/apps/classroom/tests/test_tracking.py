"""Espace enseignant : classes, préparation des séances, suivi des élèves."""


from django.urls import reverse

from apps.classroom.models import (
    Classe,
    SessionCompletion,
    Suggestion,
)
from apps.learning.models import (
    Result,
)
from apps.testing import RevisetechTestCase, make_user


class SequenceTrackingTests(RevisetechTestCase):
    """Le suivi des séquences mesure le travail effectif, pas la préparation."""

    def setUp(self):
        super().setUp()
        self.assigned = self.make_sequence(
            status="VALIDEE", name="Séquence suivie"
        )
        self.session = self.make_session(
            self.assigned, order=1, name="Séance suivie"
        )
        self.quiz = self.make_quiz(self.session, title="Quiz suivi")
        self.classe.sequences.add(self.assigned)

    def test_a_completed_session_is_counted_on_the_sequence(self):
        SessionCompletion.objects.create(
            classe=self.classe, session=self.session, is_completed=True
        )
        self.login(self.teacher)
        card = self.client.get(reverse("teacher:sequences")).context["cards"][0]
        self.assertEqual(card["done_sessions"], 1)

    def test_a_worked_activity_makes_the_student_active(self):
        Result.objects.create(
            student=self.student, activity=self.quiz, score=1, max_score=1
        )
        self.login(self.teacher)
        card = self.client.get(reverse("teacher:sequences")).context["cards"][0]
        line = card["work_lines"][0]
        self.assertEqual((line["worked"], line["total"]), (1, 1))

    def test_the_sequence_page_lists_sessions_with_their_classes(self):
        SessionCompletion.objects.create(
            classe=self.classe, session=self.session, is_completed=True
        )
        self.login(self.teacher)
        response = self.client.get(
            reverse("teacher:sequence_sessions", args=[self.assigned.id])
        )
        self.assertEqual(response.status_code, 200)
        card = response.context["cards"][0]
        self.assertEqual(card["session"], self.session)
        self.assertTrue(card["classes"][0]["completed"])
        self.assertContains(response, self.classe.name)
        self.assertContains(
            response,
            reverse(
                "teacher:session_detail",
                args=[self.assigned.id, self.session.id],
            ),
        )

    def test_the_session_page_shows_activities_students_and_inactive(self):
        idle = make_user("sans-travail")
        self.classe.students.add(idle)
        Result.objects.create(
            student=self.student, activity=self.quiz, score=1, max_score=1
        )
        self.login(self.teacher)
        response = self.client.get(
            reverse(
                "teacher:session_detail",
                args=[self.assigned.id, self.session.id],
            )
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["activities_count"], 1)
        row = response.context["student_rows"][0]
        self.assertEqual((row["done"], row["finished"]), (1, True))
        self.assertEqual(
            [student.username for student in response.context["inactive"]],
            [idle.username],
        )
        self.assertContains(response, "Quiz suivi")
        self.assertContains(response, self.student.username)
        self.assertContains(response, "Élèves n’ayant pas travaillé")
        self.assertNotContains(response, "0 élèves")

    def test_a_student_who_stopped_midway_is_marked_in_progress(self):
        self.make_quiz(self.session, title="Quiz restant")
        Result.objects.create(
            student=self.student, activity=self.quiz, score=1, max_score=1
        )
        self.login(self.teacher)
        response = self.client.get(
            reverse(
                "teacher:session_detail",
                args=[self.assigned.id, self.session.id],
            )
        )
        row = response.context["student_rows"][0]
        self.assertEqual((row["done"], row["finished"]), (1, False))
        self.assertEqual(response.context["inactive"], [])
        self.assertContains(response, "En cours")

    def test_another_teachers_sequence_is_not_reachable(self):
        foreign = self.make_sequence(
            status="VALIDEE", name="Séquence d’autrui"
        )
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        other.sequences.add(foreign)
        self.login(self.teacher)
        response = self.client.get(
            reverse("teacher:sequence_sessions", args=[foreign.id])
        )
        self.assertEqual(response.status_code, 404)

    def test_the_sequences_page_hides_the_new_class_button(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:sequences"))
        self.assertTrue(response.context["hide_class_form"])
        self.assertNotContains(response, "+ Nouvelle classe")

    def suggestable_session(self, sequence=None, name="Séance à suggérer"):
        session = self.make_session(
            sequence or self.assigned, order=2, name=name, is_validated=True
        )
        SessionCompletion.objects.create(
            classe=self.classe, session=session, is_included=True
        )
        return session

    def test_the_sequence_page_suggests_a_session_to_a_class(self):
        session = self.suggestable_session()
        self.login(self.teacher)
        url = reverse(
            "teacher:sequence_sessions", args=[self.assigned.id]
        )
        self.assertContains(
            self.client.get(url), 'id="classSuggestionModal"'
        )
        response = self.client.post(
            url,
            {
                "classe": self.classe.id,
                "session": session.id,
                "message": "Revois cette séance.",
            },
        )
        self.assertRedirects(response, url)
        suggestion = Suggestion.objects.get()
        self.assertEqual(
            (suggestion.classe, suggestion.session, suggestion.message),
            (self.classe, session, "Revois cette séance."),
        )

    def test_a_session_of_another_sequence_is_refused(self):
        other = self.make_sequence(status="VALIDEE", name="Autre séquence")
        self.classe.sequences.add(other)
        foreign = self.suggestable_session(other, name="Séance étrangère")
        self.login(self.teacher)
        response = self.client.post(
            reverse("teacher:sequence_sessions", args=[self.assigned.id]),
            {"classe": self.classe.id, "session": foreign.id},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Suggestion.objects.exists())

    def test_the_tracking_pages_never_say_preparation(self):
        self.login(self.teacher)
        urls = [
            reverse("teacher:sequences"),
            reverse("teacher:sequence_sessions", args=[self.assigned.id]),
            reverse(
                "teacher:session_detail",
                args=[self.assigned.id, self.session.id],
            ),
        ]
        for url in urls:
            with self.subTest(url=url):
                labels = [
                    crumb["label"]
                    for crumb in self.client.get(url).context["breadcrumbs"]
                ]
                self.assertNotIn("Préparation", labels)

