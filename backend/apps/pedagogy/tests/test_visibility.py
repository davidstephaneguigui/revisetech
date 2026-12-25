"""Content browsing: what the student sees, data integrity."""
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.classroom.models import (
    ActivitySelection,
    Classe,
    SessionCompletion,
    Suggestion,
    SuggestionRead,
)
from apps.core.models import Notification
from apps.learning.models import Result
from apps.pedagogy.models import (
    Activity,
    Matiere,
    PlannedSession,
    Sequence,
    Session,
    SessionActivity,
    SessionPhase,
)
from apps.pedagogy.services import fork_sequence
from apps.testing import RevisetechTestCase


class StudentVisibilityTests(RevisetechTestCase):
    def setUp(self):
        self.sequence, self.session, self.quiz = self.make_published_quiz()
        self.draft = self.make_sequence(status="DRAFT", name="Brouillon")
        self.draft_session = self.make_session(self.draft)
        self.draft_quiz = self.make_quiz(self.draft_session)
        self.login(self.student)

    def test_published_activity_is_visible(self):
        response = self.client.get(reverse("activity_detail", args=[self.quiz.id]))
        self.assertEqual(response.status_code, 200)

    def test_posting_to_the_activity_page_creates_no_result(self):
        """Report 3.2: the old page must no longer record a result."""
        self.client.post(reverse("activity_detail", args=[self.quiz.id]), {})

        self.assertFalse(
            Result.objects.filter(
                student=self.student, activity=self.quiz
            ).exists()
        )

    def test_unpublished_activity_is_hidden(self):
        response = self.client.get(reverse("activity_detail", args=[self.draft_quiz.id]))
        self.assertEqual(response.status_code, 404)

    def test_a_whiteboard_activity_renders_its_react_root(self):
        whiteboard = Activity.objects.create(
            title="Tableau de test",
            activity_type="WHITEBOARD",
        )
        whiteboard.sessions.add(self.session)
        SessionActivity.objects.filter(
            session=self.session, activity=whiteboard
        ).update(is_validated=True)
        ActivitySelection.objects.get_or_create(
            classe=self.classe,
            activity=whiteboard,
            defaults={"is_used": True},
        )

        response = self.client.get(
            reverse("activity_detail", args=[whiteboard.id])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="react-whiteboard-root"')
        self.assertContains(response, "Tableau blanc")

    def test_activity_not_selected_by_the_teacher_is_hidden(self):
        ActivitySelection.objects.filter(activity=self.quiz).update(is_used=False)
        response = self.client.get(reverse("activity_detail", args=[self.quiz.id]))
        self.assertEqual(response.status_code, 404)

    def test_local_activity_is_visible_only_to_its_class(self):
        other_class = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT", main_teacher=self.other_teacher
        )
        for classe, expected in ((self.classe, 200), (other_class, 404)):
            with self.subTest(classe=classe.name):
                local = Activity.objects.create(
                    title=f"Locale {classe.name}",
                    activity_type="EXERCISE",
                    is_local=True,
                    classe=classe,
                )
                SessionActivity.objects.create(
                    session=self.session,
                    activity=local,
                    is_validated=True,
                )
                response = self.client.get(reverse("activity_detail", args=[local.id]))
                self.assertEqual(response.status_code, expected)

    def test_teacher_can_read_unpublished_content(self):
        self.login(self.teacher)
        response = self.client.get(reverse("activity_detail", args=[self.draft_quiz.id]))
        self.assertEqual(response.status_code, 200)

    def test_anonymous_user_is_sent_to_login(self):
        self.client.logout()
        response = self.client.get(reverse("catalogue_sequence", args=[self.subject.id, self.chapter.id, self.sequence.id],))
        self.assertEqual(response.status_code, 302)

    def test_anonymous_activity_page_is_sent_to_login(self):
        self.client.logout()
        response = self.client.get(reverse("activity_detail", args=[self.quiz.id]))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])


class CoursePageRenderingTests(RevisetechTestCase):
    def setUp(self):
        self.sequence, self.session, self.quiz = self.make_published_quiz()
        self.course = Activity.objects.create(
            title="Cours structuré",
            activity_type="COURSE",
            pages=[
                {
                    "title": "Page 1",
                    "blocks": [
                        {
                            "type": "callout",
                            "title": "À retenir",
                            "tone": "primary",
                            "text": "Le **binaire** est ==essentiel== et *rapide*.\n13 = 8 + 4 + 1 = 1101.",
                        },
                        {
                            "type": "table",
                            "columns": ["Base", "Chiffres"],
                            "rows": [["2", "0, 1"]],
                        },
                    ],
                },
                {
                    "title": "Page 2",
                    "blocks": [
                        {
                            "type": "list",
                            "items": ["Premier point", "Deuxième point"],
                        },
                        {
                            "type": "paragraph",
                            "text": "<script>alert(1)</script>",
                        },
                    ],
                },
            ],
        )
        self.course.sessions.add(self.session)
        SessionActivity.objects.filter(
            session=self.session, activity=self.course
        ).update(is_validated=True)
        ActivitySelection.objects.get_or_create(
            classe=self.classe,
            activity=self.course,
            defaults={"is_used": True},
        )
        self.login(self.student)

    def test_structured_blocks_are_rendered_with_navigation(self):
        response = self.client.get(
            reverse("activity_detail", args=[self.course.id])
        )

        self.assertEqual(response.status_code, 200)
        for expected in (
            'class="course-reader"',
            'course-callout--primary',
            'class="course-list"',
            'class="course-table"',
            "data-course-next",
            "Page 2",
            "<strong>binaire</strong>",
            "<em>rapide</em>",
            "<mark>essentiel</mark>",
            "13 =<br>8 + 4 + 1 =<br>1101.",
            'class="course-page" data-course-page hidden',
        ):
            self.assertContains(response, expected)

    def test_course_text_is_escaped_before_rendering(self):
        response = self.client.get(
            reverse("activity_detail", args=[self.course.id])
        )

        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")


class LocalActivityAccessTests(RevisetechTestCase):
    def setUp(self):
        self.sequence, self.session, self.quiz = self.make_published_quiz()
        self.local = Activity.objects.create(
            title="Exercice local",
            activity_type="EXERCISE",
            is_local=True,
            classe=self.classe,
            creator=self.teacher,
        )
        SessionActivity.objects.create(
            session=self.session,
            activity=self.local,
            is_validated=True,
        )
        self.detail_url = reverse("activity_detail", args=[self.local.id])
        self.quiz_url = reverse("api_get_quiz", args=[self.local.id])

    def test_the_class_teacher_and_author_can_read_the_local_activity(self):
        for user in (self.teacher, self.regulator, self.admin):
            with self.subTest(user=user.username):
                self.login(user)
                self.assertEqual(self.client.get(self.detail_url).status_code, 200)
                self.assertEqual(self.client.get(self.quiz_url).status_code, 200)

    def test_an_author_who_is_not_the_class_teacher_can_read_the_local_activity(self):
        local = Activity.objects.create(
            title="Exercice local du concepteur",
            activity_type="EXERCISE",
            is_local=True,
            classe=self.classe,
            creator=self.designer,
        )
        SessionActivity.objects.create(
            session=self.session,
            activity=local,
            is_validated=True,
        )
        self.login(self.designer)
        self.assertEqual(
            self.client.get(reverse("activity_detail", args=[local.id])).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse("api_get_quiz", args=[local.id])).status_code,
            200,
        )

    def test_other_staff_cannot_read_the_local_activity(self):
        for user in (self.other_teacher, self.other_designer):
            with self.subTest(user=user.username):
                self.login(user)
                self.assertEqual(self.client.get(self.detail_url).status_code, 404)
                self.assertEqual(self.client.get(self.quiz_url).status_code, 403)

    def test_a_student_from_the_class_can_read_the_local_activity(self):
        ActivitySelection.objects.create(
            classe=self.classe,
            activity=self.local,
            is_used=True,
        )
        self.login(self.student)
        self.assertEqual(self.client.get(self.detail_url).status_code, 200)
        self.assertEqual(self.client.get(self.quiz_url).status_code, 200)



class SuggestionReadTests(RevisetechTestCase):
    def setUp(self):
        _, _, self.quiz = self.make_published_quiz()
        self.suggestion = Suggestion.objects.create(
            teacher=self.teacher, student=self.student, activity=self.quiz
        )
        self.url = reverse("mark_suggestion_read", args=[self.suggestion.id])

    def test_opening_a_suggestion_marks_it_read_and_goes_to_the_activity(self):
        self.login(self.student)
        response = self.client.get(self.url)
        self.assertRedirects(
            response,
            reverse("activity_detail", args=[self.quiz.id]),
            fetch_redirect_response=False,
        )
        self.assertTrue(
            SuggestionRead.objects.filter(
                suggestion=self.suggestion, student=self.student
            ).exists()
        )

    def test_another_student_cannot_open_the_suggestion(self):
        self.login(self.outsider)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertFalse(
            SuggestionRead.objects.filter(suggestion=self.suggestion).exists()
        )



class DataIntegrityTests(RevisetechTestCase):
    def test_two_sessions_cannot_share_a_number_in_a_sequence(self):
        sequence = self.make_sequence()
        self.make_session(sequence, order=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Session.objects.create(sequence=sequence, order=1, name="Doublon")

    def test_same_number_is_allowed_in_two_sequences(self):
        self.make_session(self.make_sequence(name="A"), order=1)
        self.make_session(self.make_sequence(name="B"), order=1)
        self.assertEqual(Session.objects.filter(order=1).count(), 2)

    def test_new_sequence_starts_in_progress(self):
        self.assertEqual(self.make_sequence().status, "DRAFT")

    def test_deleting_a_designer_keeps_the_sequences(self):
        """Report 1 (item from 7 November): CASCADE on the creator deletes their content."""
        sequence = self.make_sequence(status="VALIDATED")

        self.designer.delete()

        sequence.refresh_from_db()
        self.assertIsNone(sequence.creator)
        self.assertTrue(Matiere.objects.filter(pk=self.subject.pk).exists())
        self.assertTrue(Sequence.objects.filter(pk=sequence.id).exists())



class ArchiveDraftsCommandTests(RevisetechTestCase):
    def test_archives_a_long_submitted_sequence(self):
        sequence = self.make_sequence(
            status="SUBMITTED",
            submitted_at=timezone.now() - timedelta(days=100),
        )
        call_command("archive_drafts", stdout=StringIO())
        sequence.refresh_from_db()
        self.assertEqual(sequence.status, "ARCHIVED")
        self.assertEqual(sequence.archive_reason, "AUTO")
        self.assertTrue(sequence.review_actions.filter(action_type="AUTO_ARCHIVE").exists())

    def test_leaves_a_recent_submission_alone(self):
        sequence = self.make_sequence(
            status="SUBMITTED",
            submitted_at=timezone.now() - timedelta(days=10),
        )
        call_command("archive_drafts", stdout=StringIO())
        sequence.refresh_from_db()
        self.assertEqual(sequence.status, "SUBMITTED")

    def test_leaves_an_old_draft_alone(self):
        sequence = self.make_sequence(status="DRAFT")
        Sequence.objects.filter(pk=sequence.pk).update(
            created_at=timezone.now() - timedelta(days=100)
        )
        call_command("archive_drafts", stdout=StringIO())
        sequence.refresh_from_db()
        self.assertEqual(sequence.status, "DRAFT")

    def test_warns_the_creator_seven_days_before_archiving(self):
        sequence = self.make_sequence(
            status="SUBMITTED",
            submitted_at=timezone.now() - timedelta(days=84, hours=1),
        )
        call_command("archive_drafts", stdout=StringIO())

        notice = Notification.objects.get(recipient=self.designer)
        self.assertEqual(notice.kind, Notification.Kind.ARCHIVE_7_DAYS)
        self.assertEqual(notice.key, f"archive-{sequence.pk}-7d")
        self.assertIn("7 jours", notice.title)
        self.assertEqual(
            notice.link, reverse("manage_sequence", args=[sequence.pk])
        )

    def test_warns_the_creator_twenty_four_hours_before_archiving(self):
        sequence = self.make_sequence(
            status="SUBMITTED",
            submitted_at=timezone.now() - timedelta(days=89, hours=12),
        )
        call_command("archive_drafts", stdout=StringIO())

        notice = Notification.objects.get(recipient=self.designer)
        self.assertEqual(notice.kind, Notification.Kind.ARCHIVE_24_HOURS)
        self.assertEqual(notice.key, f"archive-{sequence.pk}-24h")

    def test_archive_notices_are_not_duplicated(self):
        self.make_sequence(
            status="SUBMITTED",
            submitted_at=timezone.now() - timedelta(days=84, hours=1),
        )
        call_command("archive_drafts", stdout=StringIO())
        call_command("archive_drafts", stdout=StringIO())

        self.assertEqual(Notification.objects.count(), 1)



class UnvalidatedActivityTests(RevisetechTestCase):
    def test_student_cannot_open_an_unvalidated_activity(self):
        sequence = self.make_sequence(status="VALIDATED")
        session = self.make_session(sequence, is_validated=True)
        quiz = self.make_quiz(session)
        self.classe.sequences.add(sequence)
        SessionCompletion.objects.create(classe=self.classe, session=session, is_included=True)
        ActivitySelection.objects.create(classe=self.classe, activity=quiz, is_used=True)
        self.login(self.student)
        response = self.client.get(reverse("activity_detail", args=[quiz.id]))
        self.assertEqual(response.status_code, 404)



class ForkTests(RevisetechTestCase):
    def test_fork_copies_the_sessions_and_links_the_origin(self):
        original = self.make_sequence(status="VALIDATED")
        session = self.make_session(original)
        quiz = self.make_quiz(session)

        variant = fork_sequence(original, self.other_designer, "Variante pour la 6e B")

        self.assertEqual(variant.status, "DRAFT")
        self.assertEqual(variant.parent_sequence, original)
        self.assertEqual(variant.variant_comment, "Variante pour la 6e B")
        self.assertEqual(variant.creator, self.other_designer)
        copied = variant.sessions.get()
        self.assertEqual(copied.name, session.name)
        self.assertFalse(copied.is_validated)
        self.assertEqual(copied.activities.get(), quiz)
        self.assertFalse(copied.session_activities.get().is_validated)

    def test_fork_keeps_the_global_activities_only(self):
        original = self.make_sequence(status="VALIDATED")
        session = self.make_session(original)
        quiz = self.make_quiz(session)
        self.make_quiz(
            session,
            title="Rappel de cours",
            is_local=True,
            classe=self.classe,
            creator=self.teacher,
        )

        variant = fork_sequence(original, self.other_designer)

        copied = variant.sessions.get()
        self.assertEqual(list(copied.activities.all()), [quiz])

    def test_fork_keeps_the_session_order(self):
        original = self.make_sequence(status="VALIDATED")
        self.make_session(original, order=1, name="Séance A")
        self.make_session(original, order=2, name="Séance B")

        variant = fork_sequence(original, self.other_designer)

        self.assertEqual(
            [(session.order, session.name) for session in variant.sessions.all()],
            [(1, "Séance A"), (2, "Séance B")],
        )

    def test_fork_copies_the_session_phases(self):
        original = self.make_sequence(status="VALIDATED")
        session = self.make_session(original)
        quiz = self.make_quiz(session)
        SessionPhase.objects.create(
            session=session,
            order=1,
            name="Mise en situation",
            duration_minutes=10,
            objective="Rappeler la séance précédente.",
            instructions="Projeter la vidéo puis interroger la classe.",
            activity=quiz,
        )

        variant = fork_sequence(original, self.other_designer)

        copied = variant.sessions.get().phases.get()
        self.assertEqual(copied.name, "Mise en situation")
        self.assertEqual(copied.duration_minutes, 10)
        self.assertEqual(copied.instructions, "Projeter la vidéo puis interroger la classe.")
        self.assertEqual(copied.activity, quiz)

    def test_fork_copies_the_planned_sessions(self):
        original = self.make_sequence(status="VALIDATED")
        PlannedSession.objects.create(
            sequence=original,
            order=1,
            name="Séance prévue",
            objective="Découvrir le binaire.",
            session_type="COURSE",
        )

        variant = fork_sequence(original, self.other_designer)

        copied = variant.planned_sessions.get()
        self.assertEqual((copied.order, copied.name), (1, "Séance prévue"))
        self.assertFalse(original.planned_sessions.filter(pk=copied.pk).exists())

