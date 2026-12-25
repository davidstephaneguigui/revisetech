"""Designer workshop: sequences, sessions, quizzes, activity proposals."""


from django.urls import reverse

from apps.pedagogy.models import Activity, Choice, Question
from apps.testing import RevisetechTestCase


class SequenceAutosaveTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(status="DRAFT")
        self.login(self.designer)

    def test_autosave_saves_all_characteristics(self):
        response = self.client.post(
            reverse("save_sequence_characteristics", args=[self.sequence.pk]),
            {
                "tags": "binaire, logique",
                "objectives": "Compter en binaire.",
                "modalities": "Deux séances en début d'année.",
                "credits": "2",
                "points": "50",
                "challenge_level3_points": "5",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"saved": True})
        self.sequence.refresh_from_db()
        self.assertEqual(self.sequence.tags, "binaire, logique")
        self.assertEqual(self.sequence.objectives, "Compter en binaire.")
        self.assertEqual(
            self.sequence.modalities,
            "Deux séances en début d'année.",
        )
        self.assertEqual(self.sequence.credits, 2)
        self.assertEqual(self.sequence.points, 50)
        self.assertEqual(self.sequence.challenge_level3_points, 5)

    def test_autosave_accepts_partial_empty_values(self):
        response = self.client.post(
            reverse("save_sequence_characteristics", args=[self.sequence.pk]),
            {"tags": "binaire", "objectives": "", "modalities": ""},
        )

        self.assertEqual(response.status_code, 200)
        self.sequence.refresh_from_db()
        self.assertEqual(self.sequence.tags, "binaire")
        self.assertFalse(self.sequence.objectives)
        self.assertFalse(self.sequence.modalities)

    def test_autosave_reports_a_too_long_tag(self):
        response = self.client.post(
            reverse("save_sequence_characteristics", args=[self.sequence.pk]),
            {"tags": "a" * 256, "objectives": "", "modalities": ""},
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("errors", response.json())
        self.sequence.refresh_from_db()
        self.assertEqual(self.sequence.tags, "")

    def test_another_designers_sequence_is_not_reachable(self):
        self.login(self.other_designer)
        response = self.client.post(
            reverse("save_sequence_characteristics", args=[self.sequence.pk]),
            {"tags": "x", "objectives": "", "modalities": ""},
        )

        self.assertEqual(response.status_code, 404)

    def test_a_validated_sequence_is_not_reachable(self):
        sequence = self.make_sequence(status="VALIDATED")
        response = self.client.post(
            reverse("save_sequence_characteristics", args=[sequence.pk]),
            {"tags": "x", "objectives": "", "modalities": ""},
        )

        self.assertEqual(response.status_code, 404)

    def test_teachers_cannot_open_the_autosave(self):
        self.login(self.teacher)
        response = self.client.post(
            reverse("save_sequence_characteristics", args=[self.sequence.pk]),
            {"tags": "x", "objectives": "", "modalities": ""},
        )

        self.assertEqual(response.status_code, 403)

    def test_autosave_only_accepts_post(self):
        response = self.client.get(
            reverse("save_sequence_characteristics", args=[self.sequence.pk])
        )

        self.assertEqual(response.status_code, 405)

    def test_the_sequence_page_exposes_the_autosave_url(self):
        response = self.client.get(
            reverse("manage_sequence", args=[self.sequence.pk])
        )

        self.assertContains(
            response,
            reverse("save_sequence_characteristics", args=[self.sequence.pk]),
        )
        self.assertContains(response, "sequence_autosave.js")

    def test_submitting_the_sequence_saves_the_characteristics(self):
        session = self.make_session(self.sequence, order=1)
        activity = Activity.objects.create(
            title="Cours",
            activity_type="COURSE",
        )
        activity.sessions.add(session)
        response = self.client.post(
            reverse("manage_sequence", args=[self.sequence.pk]),
            {
                "tags": "binaire",
                "objectives": "Compter en binaire.",
                "modalities": "Deux séances.",
                "credits": "1",
                "points": "100",
                "challenge_level3_points": "3",
                "submit_sequence": "1",
            },
        )

        self.sequence.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.sequence.status, "SUBMITTED")
        self.assertEqual(self.sequence.tags, "binaire")
        self.assertEqual(self.sequence.objectives, "Compter en binaire.")
        self.assertEqual(self.sequence.modalities, "Deux séances.")



class QuizQuestionEditingTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(status="DRAFT")
        self.session = self.make_session(self.sequence, order=1)
        self.quiz = self.make_quiz(self.session, questions=0)
        self.login(self.designer)

    def test_the_question_list_links_to_editing(self):
        question = Question.objects.create(
            activity=self.quiz,
            text="Question",
            order=1,
        )

        response = self.client.get(
            reverse("manage_quiz_questions", args=[self.quiz.id])
        )

        self.assertContains(
            response,
            reverse("edit_question", args=[question.id]),
        )

    def test_the_edit_page_prefills_the_order_words(self):
        question = Question.objects.create(
            activity=self.quiz,
            text="Remets la phrase.",
            order=1,
            question_type="ORDER_WORDS",
            payload={"words": ["le", "chat", "dort"]},
        )

        response = self.client.get(
            reverse("edit_question", args=[question.id])
        )

        self.assertContains(response, "le, chat, dort")

    def test_editing_a_choice_question_keeps_its_choices(self):
        question = Question.objects.create(
            activity=self.quiz,
            text="Ancienne question",
            order=1,
        )
        Choice.objects.create(question=question, text="5", is_correct=True)
        Choice.objects.create(question=question, text="3", is_correct=False)

        response = self.client.post(
            reverse("edit_question", args=[question.id]),
            {
                "text": "Nouvelle question",
                "order": 2,
                "question_type": "CHOICE",
            },
        )

        self.assertEqual(response.status_code, 302)
        question.refresh_from_db()
        self.assertEqual(question.text, "Nouvelle question")
        self.assertEqual(question.order, 2)
        self.assertEqual(question.choices.count(), 2)

    def test_editing_an_order_words_question_updates_its_payload(self):
        question = Question.objects.create(
            activity=self.quiz,
            text="Remets la phrase.",
            order=1,
            question_type="ORDER_WORDS",
            payload={"words": ["le", "chat", "dort"]},
        )

        response = self.client.post(
            reverse("edit_question", args=[question.id]),
            {
                "text": "Remets la phrase.",
                "order": 1,
                "question_type": "ORDER_WORDS",
                "order_words": "le, chien, dort",
            },
        )

        self.assertEqual(response.status_code, 302)
        question.refresh_from_db()
        self.assertEqual(
            question.payload,
            {"words": ["le", "chien", "dort"]},
        )

    def test_editing_a_fill_blank_question_updates_its_answers(self):
        question = Question.objects.create(
            activity=self.quiz,
            text="Le ___ dort sur le ___.",
            order=1,
            question_type="FILL_BLANK",
            payload={"answers": ["chat", "canapé"]},
        )

        response = self.client.post(
            reverse("edit_question", args=[question.id]),
            {
                "text": "Le ___ dort sur le ___.",
                "order": 1,
                "question_type": "FILL_BLANK",
                "fill_answers": "chien | tapis",
            },
        )

        self.assertEqual(response.status_code, 302)
        question.refresh_from_db()
        self.assertEqual(
            question.payload,
            {"answers": ["chien", "tapis"]},
        )

    def test_the_edit_page_prefills_the_position_slots(self):
        question = Question.objects.create(
            activity=self.quiz,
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

        response = self.client.get(
            reverse("edit_question", args=[question.id])
        )

        self.assertContains(response, "8 | 1")
        self.assertContains(response, "4 | 1")

    def test_editing_a_position_slots_question_updates_its_positions(self):
        question = Question.objects.create(
            activity=self.quiz,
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

        response = self.client.post(
            reverse("edit_question", args=[question.id]),
            {
                "text": "14(10) = … en binaire.",
                "order": 1,
                "question_type": "POSITION_SLOTS",
                "position_slots": "8 | 1\n4 | 1\n2 | 1\n1 | 0",
            },
        )

        self.assertEqual(response.status_code, 302)
        question.refresh_from_db()
        self.assertEqual(
            question.payload["positions"],
            [
                {"label": "8", "answer": "1"},
                {"label": "4", "answer": "1"},
                {"label": "2", "answer": "1"},
                {"label": "1", "answer": "0"},
            ],
        )

    def test_editing_a_question_to_another_type_removes_its_choices(self):
        question = Question.objects.create(
            activity=self.quiz,
            text="Ancienne question",
            order=1,
        )
        Choice.objects.create(question=question, text="5", is_correct=True)

        response = self.client.post(
            reverse("edit_question", args=[question.id]),
            {
                "text": "Le ___ dort.",
                "order": 1,
                "question_type": "FILL_BLANK",
                "fill_answers": "chat",
            },
        )

        self.assertEqual(response.status_code, 302)
        question.refresh_from_db()
        self.assertEqual(question.question_type, "FILL_BLANK")
        self.assertEqual(question.payload, {"answers": ["chat"]})
        self.assertFalse(question.choices.exists())

    def test_editing_a_question_of_a_validated_activity_is_refused(self):
        validated = self.make_sequence(status="VALIDATED")
        session = self.make_session(validated, order=1)
        quiz = self.make_quiz(session, questions=0)
        question = Question.objects.create(
            activity=quiz,
            text="Question",
            order=1,
        )

        response = self.client.post(
            reverse("edit_question", args=[question.id]),
            {
                "text": "Modifiée",
                "order": 1,
                "question_type": "CHOICE",
            },
        )

        self.assertEqual(response.status_code, 302)
        question.refresh_from_db()
        self.assertEqual(question.text, "Question")

    def test_the_activity_page_links_to_the_questions(self):
        response = self.client.get(
            reverse("edit_activity", args=[self.quiz.id])
        )

        self.assertContains(
            response,
            reverse("manage_quiz_questions", args=[self.quiz.id]),
        )
        self.assertContains(response, "Gérer les questions")


class AiModalAccessTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(status="DRAFT")
        self.session = self.make_session(self.sequence, order=1)
        self.login(self.designer)

    def test_the_new_sequence_modal_has_one_ai_access_and_the_warning(self):
        response = self.client.get(reverse("designer_dashboard"))
        content = response.content.decode()

        self.assertEqual(
            content.count(f'href="{reverse("sequence_generation")}"'),
            1,
        )
        self.assertContains(response, "Le document est envoyé à DeepSeek")
        self.assertContains(
            response,
            "n’y mettez aucune donnée personnelle d’élève",
        )

    def test_the_new_session_modal_has_one_ai_access_and_the_warning(self):
        response = self.client.get(
            reverse("manage_sequence", args=[self.sequence.pk])
        )
        content = response.content.decode()

        self.assertEqual(
            content.count(
                f'href="{reverse("sessions_generation", args=[self.sequence.pk])}"'
            ),
            1,
        )
        self.assertContains(response, "Le document est envoyé à DeepSeek")
        self.assertContains(
            response,
            reverse("session_construction_guide", args=[self.sequence.pk]),
        )

    def test_the_new_activity_modal_has_one_ai_access_and_the_warning(self):
        response = self.client.get(
            reverse(
                "manage_session",
                args=[self.sequence.pk, self.session.pk],
            )
        )
        content = response.content.decode()

        self.assertEqual(
            content.count(
                f'href="{reverse("activity_generation", args=[self.session.pk])}"'
            ),
            1,
        )
        self.assertContains(response, "Le document est envoyé à DeepSeek")



class ActivityBadgeColorTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(status="DRAFT")
        self.session = self.make_session(self.sequence, order=1)
        self.course = Activity.objects.create(
            title="Cours coloré",
            activity_type="COURSE",
            nature="LEARNING",
        )
        self.course.sessions.add(self.session)
        self.quiz = self.make_quiz(
            self.session,
            title="Quiz coloré",
            nature="PRACTICE",
        )
        self.login(self.designer)

    def test_the_session_page_uses_distinct_type_and_nature_badges(self):
        response = self.client.get(
            reverse("manage_session", args=[self.sequence.pk, self.session.pk])
        )

        for css_class in (
            "badge-type-learning",
            "badge-type-practice",
            "badge-nature-learning",
            "badge-nature-practice",
        ):
            self.assertContains(response, css_class)
        self.assertContains(response, "background-color: hsl(")

    def test_the_activity_page_uses_the_type_badge_class(self):
        response = self.client.get(
            reverse("activity_detail", args=[self.quiz.id])
        )

        self.assertContains(response, "badge-type-practice")
        self.assertContains(response, "background-color: hsl(")
