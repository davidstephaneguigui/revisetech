"""Designer workshop: sequences, sessions, quizzes, activity proposals."""

import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from apps.authoring.forms import ActivityForm
from apps.pedagogy.models import Activity
from apps.testing import RevisetechTestCase


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix="revisetech-tests-"))
class ActivityAndQuizTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(status="DRAFT")
        self.session = self.make_session(self.sequence)
        self.login(self.designer)

    def test_designer_adds_an_activity_to_a_session(self):
        self.client.post(
            reverse("manage_session", args=[self.session.id]),
            {"title": "Cours sur le binaire", "activity_type": "COURSE", "content": "…"},
        )
        activity = Activity.objects.get(title="Cours sur le binaire")
        self.assertEqual(list(activity.sessions.all()), [self.session])
        self.assertEqual(activity.creator, self.designer)

    def test_the_session_page_shows_activities_as_clickable_cards(self):
        quiz = self.make_quiz(self.session, title="Quiz de la séance")
        course = Activity.objects.create(
            title="Cours sur le binaire", activity_type="COURSE"
        )
        course.sessions.add(self.session)

        response = self.client.get(
            reverse("manage_session", args=[self.sequence.id, self.session.id])
        )

        self.assertContains(response, "activity-grid")
        self.assertContains(response, "stretched-link")
        self.assertContains(response, reverse("edit_activity", args=[course.id]))
        self.assertContains(response, reverse("edit_activity", args=[quiz.id]))
        self.assertContains(
            response, reverse("manage_quiz_questions", args=[quiz.id])
        )

    def test_designer_adds_a_question_with_its_choices(self):
        quiz = self.make_quiz(self.session, questions=0)
        self.client.post(
            reverse("manage_quiz_questions", args=[quiz.id]),
            {
                "text": "Combien vaut 101 en binaire ?",
                "order": 1,
                "choice_1": "5",
                "choice_2": "3",
                "choice_3": "",
                "choice_4": "",
                "correct_choice": "1",
            },
        )
        question = quiz.questions.get()
        self.assertEqual(question.choices.count(), 2)
        self.assertEqual(question.choices.get(is_correct=True).text, "5")

    def test_designer_adds_a_written_question_without_choices(self):
        exercise = Activity.objects.create(
            title="Exercice écrit", activity_type="EXERCISE"
        )
        exercise.sessions.add(self.session)

        self.client.post(
            reverse("manage_quiz_questions", args=[exercise.id]),
            {
                "text": "Que fait une porte ET ?",
                "order": 1,
                "question_type": "WRITTEN",
                "expected_answer": "Sa sortie vaut 1 si les deux entrées valent 1.",
                "keywords": "ET, sortie",
            },
        )

        question = exercise.questions.get()
        self.assertEqual(question.question_type, "WRITTEN")
        self.assertEqual(question.choices.count(), 0)
        self.assertEqual(question.keywords, "ET, sortie")

    def test_designer_adds_an_order_words_question(self):
        exercise = Activity.objects.create(
            title="Phrase à remettre",
            activity_type="EXERCISE",
        )
        exercise.sessions.add(self.session)

        response = self.client.post(
            reverse("manage_quiz_questions", args=[exercise.id]),
            {
                "text": "Remets la phrase dans l'ordre.",
                "order": 1,
                "question_type": "ORDER_WORDS",
                "order_words": "le, chat, dort",
            },
        )

        self.assertEqual(response.status_code, 302)
        question = exercise.questions.get()
        self.assertEqual(question.question_type, "ORDER_WORDS")
        self.assertEqual(
            question.payload,
            {"words": ["le", "chat", "dort"]},
        )

    def test_order_words_needs_at_least_two_words(self):
        exercise = Activity.objects.create(
            title="Phrase incomplète",
            activity_type="EXERCISE",
        )
        exercise.sessions.add(self.session)

        response = self.client.post(
            reverse("manage_quiz_questions", args=[exercise.id]),
            {
                "text": "Remets la phrase dans l'ordre.",
                "order": 1,
                "question_type": "ORDER_WORDS",
                "order_words": "seul",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(exercise.questions.exists())

    def test_designer_adds_a_fill_blank_question(self):
        exercise = Activity.objects.create(
            title="Texte à compléter",
            activity_type="EXERCISE",
        )
        exercise.sessions.add(self.session)

        response = self.client.post(
            reverse("manage_quiz_questions", args=[exercise.id]),
            {
                "text": "Le ___ dort sur le ___.",
                "order": 1,
                "question_type": "FILL_BLANK",
                "fill_answers": "chat | canapé",
            },
        )

        self.assertEqual(response.status_code, 302)
        question = exercise.questions.get()
        self.assertEqual(question.question_type, "FILL_BLANK")
        self.assertEqual(
            question.payload,
            {"answers": ["chat", "canapé"]},
        )

    def test_fill_blank_needs_one_answer_per_hole(self):
        exercise = Activity.objects.create(
            title="Trous incohérents",
            activity_type="EXERCISE",
        )
        exercise.sessions.add(self.session)

        response = self.client.post(
            reverse("manage_quiz_questions", args=[exercise.id]),
            {
                "text": "Le ___ dort sur le ___.",
                "order": 1,
                "question_type": "FILL_BLANK",
                "fill_answers": "chat",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(exercise.questions.exists())

    def test_designer_adds_a_position_slots_question(self):
        exercise = Activity.objects.create(
            title="Conversion en binaire",
            activity_type="EXERCISE",
        )
        exercise.sessions.add(self.session)

        response = self.client.post(
            reverse("manage_quiz_questions", args=[exercise.id]),
            {
                "text": "14(10) = … en binaire.",
                "order": 1,
                "question_type": "POSITION_SLOTS",
                "position_slots": "8 | 1\n4 | 1\n2 | 1\n1 | 0",
            },
        )

        self.assertEqual(response.status_code, 302)
        question = exercise.questions.get()
        self.assertEqual(question.question_type, "POSITION_SLOTS")
        self.assertEqual(
            question.payload,
            {
                "positions": [
                    {"label": "8", "answer": "1"},
                    {"label": "4", "answer": "1"},
                    {"label": "2", "answer": "1"},
                    {"label": "1", "answer": "0"},
                ],
                "input_mode": "numeric",
            },
        )

    def test_position_slots_with_letters_use_the_text_keyboard(self):
        exercise = Activity.objects.create(
            title="Conversion en hexadécimal",
            activity_type="EXERCISE",
        )
        exercise.sessions.add(self.session)

        response = self.client.post(
            reverse("manage_quiz_questions", args=[exercise.id]),
            {
                "text": "255(10) = … en hexadécimal.",
                "order": 1,
                "question_type": "POSITION_SLOTS",
                "position_slots": "16 | F\n1 | F",
            },
        )

        self.assertEqual(response.status_code, 302)
        question = exercise.questions.get()
        self.assertEqual(question.payload["input_mode"], "text")

    def test_position_slots_need_label_and_answer_per_line(self):
        exercise = Activity.objects.create(
            title="Positions invalides",
            activity_type="EXERCISE",
        )
        exercise.sessions.add(self.session)

        response = self.client.post(
            reverse("manage_quiz_questions", args=[exercise.id]),
            {
                "text": "Conversion.",
                "order": 1,
                "question_type": "POSITION_SLOTS",
                "position_slots": "8 1",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(exercise.questions.exists())

    def test_designer_adds_a_question_to_a_quiz(self):
        quiz = Activity.objects.create(
            title="Quiz de fin de séquence",
            activity_type="QUIZ",
        )
        quiz.sessions.add(self.session)

        response = self.client.post(
            reverse("manage_quiz_questions", args=[quiz.id]),
            {
                "text": "Que vaut 101 en binaire ?",
                "order": 1,
                "choice_1": "5",
                "choice_2": "3",
                "choice_3": "",
                "choice_4": "",
                "correct_choice": "1",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(quiz.questions.count(), 1)

    def test_a_choice_question_needs_its_correct_choice(self):
        quiz = self.make_quiz(self.session, questions=0)

        self.client.post(
            reverse("manage_quiz_questions", args=[quiz.id]),
            {
                "text": "Question sans bonne réponse",
                "order": 1,
                "question_type": "CHOICE",
                "choice_1": "a",
            },
        )

        self.assertFalse(quiz.questions.exists())

    def test_other_designer_cannot_edit_the_quiz(self):
        quiz = self.make_quiz(self.session)
        self.login(self.other_designer)
        response = self.client.get(reverse("manage_quiz_questions", args=[quiz.id]))
        self.assertEqual(response.status_code, 404)

    def test_designer_deletes_a_question(self):
        quiz = self.make_quiz(self.session, questions=2)
        self.client.post(reverse("delete_question", args=[quiz.questions.first().id]))
        self.assertEqual(quiz.questions.count(), 1)

    def test_html_file_upload_is_refused(self):
        """Report 2.6: the type of uploaded files is not checked."""
        page = SimpleUploadedFile(
            "piege.html", b"<script>alert(1)</script>", content_type="text/html"
        )
        self.client.post(
            reverse("manage_session", args=[self.session.id]),
            {"title": "Fichier piégé", "activity_type": "COURSE", "file_upload": page},
        )
        self.assertFalse(Activity.objects.filter(title="Fichier piégé").exists())

    def test_a_pdf_file_is_accepted(self):
        """A file from the closed list passes validation."""
        form = ActivityForm(
            data={"title": "Cours en PDF", "activity_type": "COURSE"},
            files={
                "file_upload": SimpleUploadedFile(
                    "cours.pdf", b"%PDF-1.4", content_type="application/pdf"
                )
            },
        )

        self.assertTrue(form.is_valid())

    def test_audio_video_and_package_files_are_accepted(self):
        for filename in (
            "podcast.mp3",
            "capsule.mp4",
            "animation.scorm",
            "exercice.h5p",
        ):
            with self.subTest(filename=filename):
                form = ActivityForm(
                    data={"title": "Média", "activity_type": "COURSE"},
                    files={
                        "file_upload": SimpleUploadedFile(filename, b"data")
                    },
                )
                self.assertTrue(form.is_valid(), form.errors)

    def test_editing_an_activity_of_a_validated_sequence_is_refused(self):
        sequence, session, quiz = self.make_published_quiz()
        get_response = self.client.get(reverse("edit_activity", args=[quiz.id]))
        response = self.client.post(
            reverse("edit_activity", args=[quiz.id]),
            {"title": "Titre modifié après publication", "activity_type": "QUIZ"},
        )
        quiz.refresh_from_db()
        sequence.refresh_from_db()
        self.assertEqual(get_response.status_code, 302)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(quiz.title, "Quiz de test")
        self.assertFalse(sequence.has_unreviewed_changes)

    def test_editing_an_activity_shared_with_a_validated_sequence_is_refused(self):
        first_sequence, first_session, quiz = self.make_published_quiz()
        draft_sequence = self.make_sequence(name="Séquence partagée")
        self.make_session(draft_sequence).activities.add(quiz)

        response = self.client.post(
            reverse("edit_activity", args=[quiz.id]),
            {"title": "Titre partagé", "activity_type": "QUIZ"},
        )

        quiz.refresh_from_db()
        first_sequence.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(quiz.title, "Quiz de test")
        self.assertFalse(first_sequence.has_unreviewed_changes)

    def test_adding_an_activity_flags_the_sequence(self):
        self.client.post(
            reverse("manage_session", args=[self.session.id]),
            {
                "title": "Activité ajoutée",
                "activity_type": "COURSE",
                "content": "Contenu",
            },
        )
        self.sequence.refresh_from_db()
        self.assertTrue(self.sequence.has_unreviewed_changes)

    def test_adding_a_question_flags_the_sequence(self):
        quiz = self.make_quiz(self.session, questions=0)
        self.client.post(
            reverse("manage_quiz_questions", args=[quiz.id]),
            {
                "text": "Nouvelle question",
                "order": 1,
                "choice_1": "Oui",
                "choice_2": "Non",
                "choice_3": "",
                "choice_4": "",
                "correct_choice": "1",
            },
        )
        self.sequence.refresh_from_db()
        self.assertTrue(self.sequence.has_unreviewed_changes)



class ChallengeActivityTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence()
        self.session = self.make_session(self.sequence)
        self.quiz = self.make_quiz(self.session, title="Quiz de test")

    def edit(self, **fields):
        data = {
            "title": self.quiz.title,
            "activity_type": "QUIZ",
            "content": "",
            "external_url": "",
            "is_challenge": "",
            "difficulty": "",
            "objective": "",
        }
        data.update(fields)
        return self.client.post(reverse("edit_activity", args=[self.quiz.id]), data)

    def test_a_challenge_keeps_its_difficulty_and_objective(self):
        self.login(self.designer)
        response = self.edit(
            is_challenge="on",
            difficulty="3",
            objective="Mobiliser toute la séquence.",
        )

        self.assertRedirects(
            response,
            reverse("manage_session", args=[self.session.id]),
            fetch_redirect_response=False,
        )
        self.quiz.refresh_from_db()
        self.assertTrue(self.quiz.is_challenge)
        self.assertEqual(self.quiz.difficulty, 3)
        self.assertEqual(self.quiz.objective, "Mobiliser toute la séquence.")

    def test_a_challenge_without_difficulty_is_refused(self):
        self.login(self.designer)
        response = self.edit(is_challenge="on")

        self.assertEqual(response.status_code, 200)
        self.assertIn("difficulty", response.context["form"].errors)
        self.quiz.refresh_from_db()
        self.assertFalse(self.quiz.is_challenge)

    def test_an_activity_that_is_not_a_challenge_drops_the_difficulty(self):
        self.quiz.is_challenge = True
        self.quiz.difficulty = 2
        self.quiz.save()

        self.login(self.designer)
        self.edit(difficulty="2")

        self.quiz.refresh_from_db()
        self.assertFalse(self.quiz.is_challenge)
        self.assertIsNone(self.quiz.difficulty)

    def test_the_challenge_fields_live_inside_the_accordion(self):
        self.login(self.designer)
        content = self.client.get(
            reverse("edit_activity", args=[self.quiz.id])
        ).content.decode()

        self.assertIn('id="challenge-fields-toggle"', content)
        self.assertEqual(content.count('id="id_difficulty"'), 1)
        self.assertLess(
            content.index('id="challenge-fields"'),
            content.index('id="id_difficulty"'),
        )

    def test_the_new_activity_modal_has_the_challenge_accordion(self):
        self.login(self.designer)
        response = self.client.get(
            reverse("manage_session", args=[self.sequence.id, self.session.id])
        )

        self.assertContains(response, 'id="challenge-fields-toggle"')

