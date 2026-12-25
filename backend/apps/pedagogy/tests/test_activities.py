"""Content browsing: what the student sees, data integrity."""
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from apps.pedagogy.models import (
    Activity,
    Choice,
    Question,
)
from apps.pedagogy.services import clone_activity
from apps.testing import RevisetechTestCase


class ActivityBadgeClassTests(RevisetechTestCase):
    def test_learning_uses_violet_shades_and_practice_blue_shades(self):
        course = Activity.objects.create(
            title="Cours sur le binaire",
            activity_type="COURSE",
            nature="LEARNING",
        )
        exercise = Activity.objects.create(
            title="Exercice sur le binaire",
            activity_type="EXERCISE",
            nature="LEARNING",
        )
        quiz = Activity.objects.create(
            title="Quiz sur le binaire",
            activity_type="QUIZ",
            nature="PRACTICE",
        )
        tp = Activity.objects.create(
            title="TP sur le binaire",
            activity_type="TP",
            nature="PRACTICE",
        )

        self.assertEqual(course.type_badge_class, "badge-type-learning")
        self.assertEqual(exercise.type_badge_class, "badge-type-learning")
        self.assertEqual(quiz.type_badge_class, "badge-type-practice")
        self.assertEqual(tp.type_badge_class, "badge-type-practice")
        self.assertEqual(course.nature_badge_class, "badge-nature-learning")
        self.assertEqual(quiz.nature_badge_class, "badge-nature-practice")
        self.assertNotEqual(course.nature_badge_class, quiz.nature_badge_class)

        learning_colors = {
            course.type_badge_color, exercise.type_badge_color,
        }
        practice_colors = {quiz.type_badge_color, tp.type_badge_color}
        self.assertEqual(len(learning_colors), 2)
        self.assertEqual(len(practice_colors), 2)
        self.assertEqual(len(learning_colors | practice_colors), 4)
        for color in learning_colors | practice_colors:
            self.assertRegex(color, r"^hsl\(\d+, \d+%, \d+%\)$")
        self.assertIn("background-color:", course.type_badge_style)

    def test_future_activity_types_receive_their_own_shade(self):
        project = Activity(
            title="Projet",
            activity_type="PROJECT",
            nature="LEARNING",
        )
        oral = Activity(
            title="Oral",
            activity_type="ORAL",
            nature="LEARNING",
        )

        self.assertEqual(project.type_badge_class, "badge-type-learning")
        self.assertEqual(oral.type_badge_class, "badge-type-learning")
        self.assertNotEqual(project.type_badge_color, oral.type_badge_color)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix="revisetech-tests-"))
class ActivityCloneTests(RevisetechTestCase):
    def build_source(self):
        source = Activity.objects.create(
            title="Quiz bilan",
            activity_type="QUIZ",
            is_challenge=True,
            difficulty=2,
            objective="Mobiliser toute la séquence.",
            content="Consignes du quiz.",
            external_url="https://example.com/bilan",
            file_upload=SimpleUploadedFile(
                "sujet.pdf", b"%PDF-1.4", content_type="application/pdf"
            ),
            creator=self.designer,
        )
        Question.objects.create(
            activity=source,
            text="Expliquez la conversion.",
            order=1,
            question_type="WRITTEN",
            expected_answer="On divise par deux successivement.",
            keywords="binaire, division",
            notion="Conversion par divisions",
            correction="On divise par deux et on lit les restes à l'envers.",
        )
        choice_question = Question.objects.create(
            activity=source,
            text="Quelle est la valeur de 101 ?",
            order=2,
        )
        Choice.objects.create(question=choice_question, text="5", is_correct=True)
        Choice.objects.create(question=choice_question, text="3", is_correct=False)
        return source

    def test_clone_copies_every_field_and_preserves_lineage(self):
        source = self.build_source()

        clone = clone_activity(source, creator=self.other_designer)

        self.assertEqual(clone.creator, self.other_designer)
        self.assertEqual(clone.cloned_from, source)
        self.assertEqual(clone.title, "Quiz bilan (Copie)")
        self.assertEqual(clone.activity_type, "QUIZ")
        self.assertTrue(clone.is_challenge)
        self.assertEqual(clone.difficulty, 2)
        self.assertEqual(clone.objective, "Mobiliser toute la séquence.")
        self.assertEqual(clone.content, "Consignes du quiz.")
        self.assertEqual(clone.external_url, "https://example.com/bilan")
        self.assertFalse(clone.is_local)
        self.assertIsNone(clone.classe)
        self.assertEqual(source.clones.count(), 1)

        clone.file_upload.open("rb")
        try:
            self.assertEqual(clone.file_upload.read(), b"%PDF-1.4")
        finally:
            clone.file_upload.close()

        written = clone.questions.get(order=1)
        self.assertEqual(written.question_type, "WRITTEN")
        self.assertEqual(written.expected_answer, "On divise par deux successivement.")
        self.assertEqual(written.keywords, "binaire, division")
        self.assertEqual(written.notion, "Conversion par divisions")
        self.assertEqual(
            written.correction,
            "On divise par deux et on lit les restes à l'envers.",
        )
        choice_question = clone.questions.get(order=2)
        self.assertEqual(choice_question.choices.count(), 2)
        self.assertTrue(choice_question.choices.get(text="5").is_correct)

    def test_a_clone_of_a_clone_keeps_its_direct_pedigree(self):
        source = self.build_source()
        designer_clone = clone_activity(source, creator=self.other_designer)
        teacher_clone = clone_activity(
            designer_clone,
            creator=self.teacher,
            is_local=True,
            classe=self.classe,
        )

        self.assertEqual(teacher_clone.cloned_from, designer_clone)
        self.assertEqual(teacher_clone.creator, self.teacher)
        self.assertTrue(teacher_clone.is_local)
        self.assertEqual(teacher_clone.classe, self.classe)
        self.assertEqual(source.clones.count(), 1)
        self.assertEqual(designer_clone.clones.count(), 1)
