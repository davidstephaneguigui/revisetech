"""Lifecycle on the regulator side: chapter visibility, second review, invalidation."""
from django.urls import reverse

from apps.classroom.models import ActivitySelection, SessionCompletion
from apps.pedagogy.models import Activity
from apps.regulation.models import ReviewAction
from apps.testing import RevisetechTestCase


class SequenceVisibilityTests(RevisetechTestCase):
    def test_a_validated_sequence_appears_in_the_student_api(self):
        sequence = self.make_sequence(status="SUBMITTED")
        self.classe.sequences.add(sequence)
        self.login(self.regulator2)
        self.client.post(reverse("validate_content", args=[sequence.id]))
        self.login(self.student)
        response = self.client.get(reverse("api_student_sequences"))
        self.assertEqual([item["id"] for item in response.json()], [sequence.id])

    def test_validating_a_sequence_makes_its_activities_visible(self):
        sequence = self.make_sequence(
            status="SUBMITTED",
            name="Séquence validée",
        )
        session = self.make_session(sequence, order=1, name="Séance")
        quiz = self.make_quiz(session, title="Quiz visible")
        self.classe.sequences.add(sequence)
        SessionCompletion.objects.create(
            classe=self.classe,
            session=session,
            is_included=True,
        )
        ActivitySelection.objects.create(
            classe=self.classe,
            activity=quiz,
            is_used=True,
        )
        self.login(self.regulator2)

        self.client.post(
            reverse("validate_content", args=[sequence.id]),
            {"regulator_comment": "Validé."},
        )
        self.login(self.student)
        response = self.client.get(
            reverse("api_student_sequence_activities", args=[sequence.id])
        )

        self.assertEqual(
            [item["id"] for item in response.json()],
            [quiz.id],
        )


class SecondReviewTests(RevisetechTestCase):
    def setUp(self):
        self.sequence = self.make_sequence(status="SUBMITTED")
        self.url = reverse("request_second_review", args=[self.sequence.id])

    def test_regulator_asks_another_regulator(self):
        self.login(self.regulator)
        self.client.post(self.url)
        self.sequence.refresh_from_db()
        self.assertEqual(self.sequence.status, "SUBMITTED")
        self.assertTrue(self.sequence.needs_second_review)
        self.assertEqual(self.sequence.first_regulator, self.regulator)

    def test_request_is_logged(self):
        self.login(self.regulator)
        self.client.post(self.url)
        action = ReviewAction.objects.get()
        self.assertEqual(action.action_type, "REQUEST_SECOND_REVIEW")

    def test_validated_sequence_cannot_ask_for_a_second_review(self):
        validated = self.make_sequence(status="VALIDATED")
        self.login(self.regulator)
        self.client.post(reverse("request_second_review", args=[validated.id]))
        validated.refresh_from_db()
        self.assertFalse(validated.needs_second_review)

    def test_student_cannot_ask_for_a_second_review(self):
        self.login(self.student)
        self.assertEqual(self.client.post(self.url).status_code, 403)

    def test_get_request_is_refused(self):
        self.login(self.regulator)
        self.assertEqual(self.client.get(self.url).status_code, 405)


class DevalidationTests(RevisetechTestCase):
    def setUp(self):
        self.sequence, self.session, self.quiz = self.make_published_quiz()
        self.url = reverse("invalidate_sequence", args=[self.sequence.id])

    def test_regulator_sends_a_validated_sequence_back_to_work(self):
        self.login(self.regulator)
        self.client.post(self.url, {"reason": "ERROR", "comment": "Objectifs à revoir."})
        self.sequence.refresh_from_db()
        self.assertEqual(self.sequence.status, "DRAFT")

    def test_devalidation_needs_a_comment(self):
        self.login(self.regulator)
        self.client.post(self.url, {"reason": "ERROR", "comment": ""})
        self.sequence.refresh_from_db()
        self.assertEqual(self.sequence.status, "VALIDATED")

    def test_student_cannot_devalidate(self):
        self.login(self.student)
        response = self.client.post(self.url, {"reason": "ERROR", "comment": "Non."})
        self.sequence.refresh_from_db()
        self.assertEqual(self.sequence.status, "VALIDATED")
        self.assertEqual(response.status_code, 403)

    def test_devalidation_hides_the_sequence_from_the_student(self):
        self.login(self.regulator)
        self.client.post(self.url, {"reason": "ERROR", "comment": "Objectifs à revoir."})
        self.login(self.student)
        response = self.client.get(reverse("api_student_sequences"))
        self.assertEqual(response.json(), [])


class RegulatorPagesTests(RevisetechTestCase):
    def setUp(self):
        self.draft = self.make_sequence(status="DRAFT", name="Brouillon confidentiel")

    def test_exam_page_opens_for_regulator(self):
        self.login(self.regulator)
        response = self.client.get(reverse("regulator_sequence_exam", args=[self.draft.id]))
        self.assertEqual(response.status_code, 200)

    def test_student_cannot_read_a_draft_through_the_exam_page(self):
        """Report 2.2: regulator_sequence_exam has no role check."""
        self.login(self.student)
        response = self.client.get(reverse("regulator_sequence_exam", args=[self.draft.id]))
        self.assertEqual(response.status_code, 403)

    def test_student_cannot_see_sequence_statistics(self):
        self.login(self.student)
        response = self.client.get(reverse("sequence_stats", args=[self.draft.id]))
        self.assertNotEqual(response.status_code, 200)

    def test_teacher_sees_sequence_statistics(self):
        self.login(self.teacher)
        response = self.client.get(reverse("sequence_stats", args=[self.draft.id]))
        self.assertEqual(response.status_code, 200)

    def test_the_exam_page_shows_sessions_as_a_grid_with_links(self):
        sequence = self.make_sequence(
            status="SUBMITTED",
            name="Séquence à examiner",
        )
        session = self.make_session(
            sequence,
            order=1,
            name="Séance à ouvrir",
        )
        self.make_quiz(session, title="Quiz de séance")
        self.login(self.regulator)

        response = self.client.get(
            reverse("regulator_sequence_exam", args=[sequence.id])
        )

        self.assertContains(response, "row-cols-lg-3")
        self.assertContains(
            response,
            reverse("regulator_session_exam", args=[session.id]),
        )
        self.assertContains(response, "1 activité")

    def test_the_session_exam_page_shows_activities_as_collapsed_accordions(self):
        sequence = self.make_sequence(status="SUBMITTED", name="Séquence")
        session = self.make_session(
            sequence,
            order=1,
            name="Séance détaillée",
        )
        quiz = self.make_quiz(session, title="Quiz détaillé")
        self.login(self.regulator)

        response = self.client.get(
            reverse("regulator_session_exam", args=[session.id])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "accordion-button collapsed")
        self.assertContains(response, f'id="activity-{quiz.id}"')
        self.assertContains(response, "Question 1")
        self.assertContains(response, "Bonne réponse")

    def test_the_session_exam_shows_pages_and_typed_answers(self):
        sequence = self.make_sequence(status="SUBMITTED", name="Séquence")
        session = self.make_session(sequence, order=1, name="Séance")
        course = Activity.objects.create(
            title="Cours en pages",
            activity_type="COURSE",
            pages=[
                {
                    "title": "Page du cours",
                    "blocks": [
                        {
                            "type": "paragraph",
                            "text": "Le **binaire** est une base 2.",
                        }
                    ],
                }
            ],
        )
        course.sessions.add(session)
        quiz = self.make_quiz(session, title="Quiz à positions", questions=0)
        quiz.questions.create(
            text="14(10) = … en binaire.",
            order=1,
            question_type="POSITION_SLOTS",
            payload={
                "positions": [
                    {"label": "8", "answer": "1"},
                    {"label": "4", "answer": "1"},
                ],
                "input_mode": "numeric",
            },
        )
        self.login(self.regulator)

        response = self.client.get(
            reverse("regulator_session_exam", args=[session.id])
        )

        self.assertContains(response, "Page du cours")
        self.assertContains(response, "Le <strong>binaire</strong> est une base 2.")
        self.assertContains(response, "Positions attendues")
        self.assertContains(response, "8 → 1")
        self.assertContains(response, "4 → 1")

    def test_student_cannot_open_a_session_exam(self):
        sequence = self.make_sequence(status="SUBMITTED", name="Séquence")
        session = self.make_session(sequence, order=1, name="Séance")
        self.login(self.student)

        response = self.client.get(
            reverse("regulator_session_exam", args=[session.id])
        )

        self.assertEqual(response.status_code, 403)

    def test_regulator_sets_and_clears_the_program_rank(self):
        sequence = self.make_sequence(
            status="VALIDATED",
            name="Séquence classée",
        )
        self.login(self.regulator)
        url = reverse("set_sequence_program_rank", args=[sequence.id])

        response = self.client.post(url, {"program_rank": "3"})
        sequence.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(sequence.program_rank, 3)

        exam = self.client.get(
            reverse("regulator_sequence_exam", args=[sequence.id])
        )
        self.assertContains(exam, 'value="3"')

        self.client.post(url, {"program_rank": ""})
        sequence.refresh_from_db()
        self.assertIsNone(sequence.program_rank)

    def test_invalid_program_rank_is_refused(self):
        sequence = self.make_sequence(status="VALIDATED")
        self.login(self.regulator)

        self.client.post(
            reverse("set_sequence_program_rank", args=[sequence.id]),
            {"program_rank": "0"},
        )

        sequence.refresh_from_db()
        self.assertIsNone(sequence.program_rank)

    def test_student_cannot_set_the_program_rank(self):
        sequence = self.make_sequence(status="VALIDATED")
        self.login(self.student)

        response = self.client.post(
            reverse("set_sequence_program_rank", args=[sequence.id]),
            {"program_rank": "1"},
        )

        self.assertEqual(response.status_code, 403)