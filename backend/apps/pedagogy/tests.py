"""Consultation des contenus : ce que l'élève voit, intégrité des données."""
import tempfile
from datetime import timedelta
from io import StringIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import override_settings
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
    Chapter,
    Choice,
    Matiere,
    PlannedSession,
    Question,
    Sequence,
    Session,
    SessionActivity,
    SessionPhase,
)
from apps.pedagogy.services import clone_activity, fork_sequence
from apps.testing import RevisetechTestCase


class StudentVisibilityTests(RevisetechTestCase):
    def setUp(self):
        self.sequence, self.session, self.quiz = self.make_published_quiz()
        self.draft = self.make_sequence(status="EN_COURS", name="Brouillon")
        self.draft_session = self.make_session(self.draft)
        self.draft_quiz = self.make_quiz(self.draft_session)
        self.login(self.student)

    def test_published_activity_is_visible(self):
        response = self.client.get(reverse("activity_detail", args=[self.quiz.id]))
        self.assertEqual(response.status_code, 200)

    def test_posting_to_the_activity_page_creates_no_result(self):
        """Rapport 3.2 : l'ancienne page ne doit plus enregistrer de résultat."""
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
        self.assertEqual(self.make_sequence().status, "EN_COURS")

    def test_deleting_a_designer_keeps_the_sequences(self):
        """Rapport 1 (point du 7 novembre) : CASCADE sur le créateur supprime ses contenus."""
        sequence = self.make_sequence(status="VALIDEE")

        self.designer.delete()

        sequence.refresh_from_db()
        self.assertIsNone(sequence.creator)
        self.assertTrue(Matiere.objects.filter(pk=self.subject.pk).exists())
        self.assertTrue(Sequence.objects.filter(pk=sequence.id).exists())


class ArchiveDraftsCommandTests(RevisetechTestCase):
    def test_archives_a_long_submitted_sequence(self):
        sequence = self.make_sequence(
            status="SOUMISE",
            submitted_at=timezone.now() - timedelta(days=100),
        )
        call_command("archive_drafts", stdout=StringIO())
        sequence.refresh_from_db()
        self.assertEqual(sequence.status, "ARCHIVEE")
        self.assertEqual(sequence.archive_reason, "AUTO")
        self.assertTrue(sequence.review_actions.filter(action_type="AUTO_ARCHIVE").exists())

    def test_leaves_a_recent_submission_alone(self):
        sequence = self.make_sequence(
            status="SOUMISE",
            submitted_at=timezone.now() - timedelta(days=10),
        )
        call_command("archive_drafts", stdout=StringIO())
        sequence.refresh_from_db()
        self.assertEqual(sequence.status, "SOUMISE")

    def test_leaves_an_old_draft_alone(self):
        sequence = self.make_sequence(status="EN_COURS")
        Sequence.objects.filter(pk=sequence.pk).update(
            created_at=timezone.now() - timedelta(days=100)
        )
        call_command("archive_drafts", stdout=StringIO())
        sequence.refresh_from_db()
        self.assertEqual(sequence.status, "EN_COURS")

    def test_warns_the_creator_seven_days_before_archiving(self):
        sequence = self.make_sequence(
            status="SOUMISE",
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
            status="SOUMISE",
            submitted_at=timezone.now() - timedelta(days=89, hours=12),
        )
        call_command("archive_drafts", stdout=StringIO())

        notice = Notification.objects.get(recipient=self.designer)
        self.assertEqual(notice.kind, Notification.Kind.ARCHIVE_24_HOURS)
        self.assertEqual(notice.key, f"archive-{sequence.pk}-24h")

    def test_archive_notices_are_not_duplicated(self):
        self.make_sequence(
            status="SOUMISE",
            submitted_at=timezone.now() - timedelta(days=84, hours=1),
        )
        call_command("archive_drafts", stdout=StringIO())
        call_command("archive_drafts", stdout=StringIO())

        self.assertEqual(Notification.objects.count(), 1)


class UnvalidatedActivityTests(RevisetechTestCase):
    def test_student_cannot_open_an_unvalidated_activity(self):
        sequence = self.make_sequence(status="VALIDEE")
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
        original = self.make_sequence(status="VALIDEE")
        session = self.make_session(original)
        quiz = self.make_quiz(session)

        variant = fork_sequence(original, self.other_designer, "Variante pour la 6e B")

        self.assertEqual(variant.status, "EN_COURS")
        self.assertEqual(variant.parent_sequence, original)
        self.assertEqual(variant.variant_comment, "Variante pour la 6e B")
        self.assertEqual(variant.creator, self.other_designer)
        copied = variant.sessions.get()
        self.assertEqual(copied.name, session.name)
        self.assertFalse(copied.is_validated)
        self.assertEqual(copied.activities.get(), quiz)
        self.assertFalse(copied.session_activities.get().is_validated)

    def test_fork_keeps_the_global_activities_only(self):
        original = self.make_sequence(status="VALIDEE")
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
        original = self.make_sequence(status="VALIDEE")
        self.make_session(original, order=1, name="Séance A")
        self.make_session(original, order=2, name="Séance B")

        variant = fork_sequence(original, self.other_designer)

        self.assertEqual(
            [(session.order, session.name) for session in variant.sessions.all()],
            [(1, "Séance A"), (2, "Séance B")],
        )

    def test_fork_copies_the_session_phases(self):
        original = self.make_sequence(status="VALIDEE")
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
        original = self.make_sequence(status="VALIDEE")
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


class HierarchicalPathTests(RevisetechTestCase):
    """L'adresse porte ses parents, et l'ancienne adresse renvoie."""

    def test_chapter_is_served_under_its_own_subject(self):
        self.login(self.designer)
        url = reverse(
            "catalogue_chapter", args=[self.subject.id, self.chapter.id]
        )
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_chapter_under_another_subject_is_hidden(self):
        other = Matiere.objects.create(name="Français", creator=self.designer)
        self.login(self.designer)
        url = reverse("catalogue_chapter", args=[other.id, self.chapter.id])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_old_chapter_address_redirects_for_good(self):
        self.login(self.teacher)
        response = self.client.get(f"/chapitre/{self.chapter.id}/")
        self.assertEqual(response.status_code, 301)
        self.assertEqual(
            response["Location"],
            f'{reverse("teacher_catalogue_index")}?chapitre={self.chapter.id}',
        )

    def test_old_sequence_address_redirects_for_good(self):
        sequence = self.make_sequence(status="VALIDEE")
        self.login(self.teacher)
        response = self.client.get(f"/sequence/{sequence.id}/")
        self.assertEqual(response.status_code, 301)
        self.assertEqual(
            response["Location"],
            reverse(
                "teacher_catalogue_sequence",
                args=[self.subject.id, self.chapter.id, sequence.id],
            ),
        )

    def test_session_under_another_sequence_is_hidden(self):
        sequence = self.make_sequence(name="La bonne")
        other = self.make_sequence(name="L'autre")
        session = self.make_session(sequence)
        self.login(self.designer)
        url = reverse(
            "catalogue_session",
            args=[self.subject.id, self.chapter.id, other.id, session.id],
        )
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_old_session_address_redirects_for_good(self):
        sequence = self.make_sequence()
        session = self.make_session(sequence)
        self.login(self.teacher)
        response = self.client.get(f"/seance/{session.id}/")
        self.assertEqual(response.status_code, 301)
        self.assertEqual(
            response["Location"],
            reverse(
                "teacher_catalogue_session",
                args=[
                    self.subject.id,
                    self.chapter.id,
                    sequence.id,
                    session.id,
                ],
            ),
        )


class ContentsPagesTests(RevisetechTestCase):
    """Mes contenus : de la matière à la séance, un niveau par page."""

    def test_catalogue_is_closed_to_a_teacher_and_a_student(self):
        sequence = self.make_sequence()
        session = self.make_session(sequence)
        pages = {
            "catalogue_index": [],
            "catalogue_subject": [self.subject.id],
            "catalogue_chapter": [self.subject.id, self.chapter.id],
            "catalogue_sequence": [self.subject.id, self.chapter.id, sequence.id],
            "catalogue_session": [self.subject.id, self.chapter.id, sequence.id, session.id],
        }
        for user in (self.student, self.teacher):
            self.login(user)
            for url_name, args in pages.items():
                with self.subTest(user=user.username, page=url_name):
                    self.assertEqual(self.client.get(reverse(url_name, args=args)).status_code, 403)

    def test_index_lists_a_subject_that_has_content(self):
        self.make_sequence()
        self.login(self.designer)
        response = self.client.get(reverse("catalogue_index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.subject.name)

    def test_index_hides_a_subject_without_content(self):
        Matiere.objects.create(name="Français", creator=self.designer)
        self.login(self.designer)
        response = self.client.get(reverse("catalogue_index"))
        self.assertNotContains(response, "Français")

    def test_breadcrumb_labels_run_from_subject_to_session(self):
        sequence = self.make_sequence(name="Binaire")
        session = self.make_session(sequence)
        self.login(self.designer)
        response = self.client.get(
            reverse(
                "catalogue_session",
                args=[
                    self.subject.id,
                    self.chapter.id,
                    sequence.id,
                    session.id,
                ],
            )
        )
        self.assertEqual(
            [step["label"] for step in response.context["breadcrumbs"]],
            [
                "Accueil",
                "Mes contenus",
                self.subject.name,
                self.chapter.name,
                "Binaire",
                session.name,
            ],
        )

    def test_breadcrumb_links_walk_back_up_one_level(self):
        sequence = self.make_sequence()
        session = self.make_session(sequence)
        self.login(self.designer)
        response = self.client.get(
            reverse(
                "catalogue_session",
                args=[
                    self.subject.id,
                    self.chapter.id,
                    sequence.id,
                    session.id,
                ],
            )
        )
        urls = [step["url"] for step in response.context["breadcrumbs"]]
        self.assertEqual(urls[0], reverse("dashboard_home"))
        self.assertEqual(urls[1], reverse("catalogue_index"))
        self.assertEqual(
            urls[2], reverse("catalogue_subject", args=[self.subject.id])
        )
        self.assertEqual(
            urls[3],
            reverse("catalogue_chapter", args=[self.subject.id, self.chapter.id]),
        )
        self.assertEqual(
            urls[4],
            reverse(
                "catalogue_sequence",
                args=[self.subject.id, self.chapter.id, sequence.id],
            ),
        )
        self.assertIsNone(urls[5])

    def test_the_designer_index_keeps_its_title(self):
        self.login(self.designer)
        response = self.client.get(reverse("catalogue_index"))
        self.assertContains(response, '<h2 class="mb-3">Mes contenus</h2>')


class TeacherCatalogueTests(RevisetechTestCase):
    """La pile enseignant ne montre que les séquences affectables."""

    def setUp(self):
        super().setUp()
        self.sequence, self.session, self.quiz = self.make_published_quiz()
        self.login(self.teacher)

    def teacher_pages(self, sequence, session):
        return {
            "teacher_catalogue_index": [],
            "teacher_catalogue_sequence": [self.subject.id, self.chapter.id, sequence.id],
            "teacher_catalogue_session": [self.subject.id, self.chapter.id, sequence.id, session.id],
        }

    def test_an_assignable_sequence_opens_at_every_level(self):
        for url_name, args in self.teacher_pages(self.sequence, self.session).items():
            with self.subTest(page=url_name):
                self.assertEqual(self.client.get(reverse(url_name, args=args)).status_code, 200)

    def test_another_designers_draft_stays_out_of_the_teacher_stack(self):
        private = Matiere.objects.create(name="Français", creator=self.other_designer)
        private_chapter = Chapter.objects.create(name="Chapitre privé", matiere=private)
        draft = self.make_sequence(status="EN_COURS", name="Brouillon d'autrui", creator=self.other_designer, chapter=private_chapter)
        draft_session = self.make_session(draft)
        index_page = self.client.get(reverse("teacher_catalogue_index"))
        self.assertNotContains(index_page, "Français")
        self.assertEqual(self.client.get(reverse("teacher_catalogue_sequence", args=[private.id, private_chapter.id, draft.id])).status_code, 404)
        self.assertEqual(self.client.get(reverse("teacher_catalogue_session", args=[private.id, private_chapter.id, draft.id, draft_session.id])).status_code, 404)

    def test_a_teacher_sees_their_own_submitted_sequence(self):
        submitted = self.make_sequence(status="SOUMISE", name="Ma soumission", creator=self.teacher)
        session = self.make_session(submitted)
        self.assertEqual(self.client.get(reverse("teacher_catalogue_sequence", args=[self.subject.id, self.chapter.id, submitted.id])).status_code, 200)
        self.assertEqual(self.client.get(reverse("teacher_catalogue_session", args=[self.subject.id, self.chapter.id, submitted.id, session.id])).status_code, 200)

    def test_a_student_cannot_open_the_teacher_stack(self):
        self.login(self.student)
        for url_name, args in self.teacher_pages(self.sequence, self.session).items():
            with self.subTest(page=url_name):
                self.assertEqual(self.client.get(reverse(url_name, args=args)).status_code, 403)

    def test_the_teacher_stack_keeps_its_own_links(self):
        index_page = self.client.get(reverse("teacher_catalogue_index"))
        self.assertContains(
            index_page,
            reverse(
                "teacher_catalogue_sequence",
                args=[self.subject.id, self.chapter.id, self.sequence.id],
            ),
        )
        self.assertNotContains(index_page, "/designer/contenus/")
        session_page = self.client.get(
            reverse(
                "teacher_catalogue_session",
                args=[self.subject.id, self.chapter.id, self.sequence.id, self.session.id],
            )
        )
        urls = [step["url"] for step in session_page.context["breadcrumbs"]]
        self.assertEqual(urls[1], reverse("teacher_catalogue_index"))
        self.assertEqual(
            urls[2],
            reverse(
                "teacher_catalogue_sequence",
                args=[self.subject.id, self.chapter.id, self.sequence.id],
            ),
        )
        self.assertIsNone(urls[3])

    def test_the_teacher_index_skips_the_subject_level(self):
        response = self.client.get(reverse("teacher_catalogue_index"))
        self.assertNotContains(
            response, 'href="/teacher/contenus/matiere/%s/"' % self.subject.id
        )
        self.assertEqual(response.context["subject_tabs"], [])
        self.assertContains(response, self.chapter.name)
        self.assertContains(response, self.sequence.name)

    def test_a_chapter_appears_once_however_many_sequences(self):
        self.make_sequence(status="VALIDEE", name="Autre séquence")
        response = self.client.get(reverse("teacher_catalogue_index"))
        self.assertEqual(len(response.context["chapter_tabs"]), 1)
        self.assertEqual(len(response.context["sequence_cards"]), 2)
        self.assertContains(response, "Autre séquence")

    def test_the_chapters_are_tabs_of_the_index(self):
        other = Chapter.objects.create(
            name="Chapitre 2", matiere=self.subject
        )
        second = self.make_sequence(
            status="VALIDEE", name="Deuxième séquence", chapter=other
        )
        response = self.client.get(reverse("teacher_catalogue_index"))
        self.assertEqual(
            [tab["label"] for tab in response.context["chapter_tabs"]],
            ["Chapitre 1", "Chapitre 2"],
        )
        self.assertContains(response, f"?chapitre={other.id}")
        self.assertNotContains(response, second.name)
        switched = self.client.get(
            reverse("teacher_catalogue_index"), {"chapitre": other.id}
        )
        self.assertContains(switched, second.name)
        self.assertNotContains(switched, self.sequence.name)

    def test_a_second_subject_adds_subject_tabs(self):
        other = Matiere.objects.create(name="Français", creator=self.designer)
        chapter = Chapter.objects.create(name="Lecture", matiere=other)
        self.make_sequence(
            status="VALIDEE", name="Lecture 1", chapter=chapter
        )
        response = self.client.get(reverse("teacher_catalogue_index"))
        self.assertEqual(
            sorted(tab["label"] for tab in response.context["subject_tabs"]),
            ["Français", "Mathématiques"],
        )
        self.assertContains(response, f"?matiere={other.id}")
        switched = self.client.get(
            reverse("teacher_catalogue_index"), {"matiere": other.id}
        )
        self.assertContains(switched, "Lecture 1")
        self.assertNotContains(switched, self.sequence.name)

    def test_the_selected_class_survives_the_tabs(self):
        response = self.client.get(
            reverse("teacher_catalogue_index"), {"classe": self.classe.id}
        )
        self.assertContains(response, "Affectée")
        tab_url = response.context["chapter_tabs"][0]["url"]
        self.assertIn(
            f"?chapitre={self.chapter.id}&classe={self.classe.id}", tab_url
        )

    def test_the_teacher_subject_and_chapter_pages_are_gone(self):
        self.login(self.teacher)
        self.assertEqual(
            self.client.get(
                f"/teacher/contenus/matiere/{self.subject.id}/"
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                f"/teacher/contenus/matiere/{self.subject.id}"
                f"/chapitre/{self.chapter.id}/"
            ).status_code,
            404,
        )

    def test_the_old_subject_address_lands_on_the_index(self):
        self.login(self.teacher)
        self.assertRedirects(
            self.client.get(f"/matiere/{self.subject.id}/"),
            f"{reverse('teacher_catalogue_index')}?matiere={self.subject.id}",
            status_code=301,
            fetch_redirect_response=False,
        )

    def test_the_teacher_index_has_its_own_title(self):
        response = self.client.get(reverse("teacher_catalogue_index"))
        self.assertContains(
            response,
            '<h3 class="mb-0 fw-bold text-muted">'
            'Bibliothèque de séquences</h3>',
        )
        self.assertContains(response, "nav-pills")
        self.assertNotContains(response, "nav-tabs")


class LegacyAddressTests(RevisetechTestCase):
    """Les anciennes adresses mènent au catalogue en un seul saut."""

    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence()
        self.session = self.make_session(self.sequence)
        self.login(self.designer)

    def assertPermanentRedirect(self, url, target):
        response = self.client.get(url)
        self.assertRedirects(response, target, status_code=301, fetch_redirect_response=False)

    def test_contents_index_goes_to_the_catalogue(self):
        self.assertPermanentRedirect("/mes-contenus/", reverse("catalogue_index"))

    def test_subject_goes_to_the_catalogue(self):
        self.assertPermanentRedirect(f"/matiere/{self.subject.id}/", reverse("catalogue_subject", args=[self.subject.id]))

    def test_chapter_goes_to_the_catalogue(self):
        self.assertPermanentRedirect(f"/matiere/{self.subject.id}/chapitre/{self.chapter.id}/", reverse("catalogue_chapter", args=[self.subject.id, self.chapter.id]))

    def test_sequence_goes_to_the_catalogue(self):
        self.assertPermanentRedirect(f"/matiere/{self.subject.id}/chapitre/{self.chapter.id}/sequence/{self.sequence.id}/", reverse("catalogue_sequence", args=[self.subject.id, self.chapter.id, self.sequence.id]))

    def test_session_goes_to_the_catalogue(self):
        self.assertPermanentRedirect(f"/matiere/{self.subject.id}/chapitre/{self.chapter.id}/sequence/{self.sequence.id}/seance/{self.session.id}/", reverse("catalogue_session", args=[self.subject.id, self.chapter.id, self.sequence.id, self.session.id]))

    def test_flat_chapter_goes_straight_to_the_catalogue(self):
        self.assertPermanentRedirect(f"/chapitre/{self.chapter.id}/", reverse("catalogue_chapter", args=[self.subject.id, self.chapter.id]))

    def test_flat_sequence_goes_straight_to_the_catalogue(self):
        self.assertPermanentRedirect(f"/sequence/{self.sequence.id}/", reverse("catalogue_sequence", args=[self.subject.id, self.chapter.id, self.sequence.id]))

    def test_flat_session_goes_straight_to_the_catalogue(self):
        self.assertPermanentRedirect(f"/seance/{self.session.id}/", reverse("catalogue_session", args=[self.subject.id, self.chapter.id, self.sequence.id, self.session.id]))

    def test_a_teacher_lands_in_the_teacher_catalogue(self):
        self.login(self.teacher)
        self.assertPermanentRedirect(
            "/mes-contenus/",
            reverse("teacher_catalogue_index"),
        )

    def test_a_teacher_lands_on_the_teacher_sequence(self):
        self.login(self.teacher)
        self.assertPermanentRedirect(
            f"/sequence/{self.sequence.id}/",
            reverse(
                "teacher_catalogue_sequence",
                args=[self.subject.id, self.chapter.id, self.sequence.id],
            ),
        )

    def test_a_double_account_keeps_the_designer_catalogue(self):
        """Un concepteur porte aussi Enseignant ; l'ancienne adresse reste concepteur."""
        self.login(self.designer)
        self.assertPermanentRedirect(
            "/mes-contenus/",
            reverse("catalogue_index"),
        )

    def test_a_student_gets_403_on_a_legacy_address(self):
        self.login(self.student)
        response = self.client.get("/mes-contenus/")
        self.assertEqual(response.status_code, 403)

    def test_a_chapter_under_another_subject_still_404s(self):
        other = Matiere.objects.create(name="Français", creator=self.designer)
        response = self.client.get(f"/matiere/{other.id}/chapitre/{self.chapter.id}/")
        self.assertEqual(response.status_code, 404)


class TeacherCatalogueAssignmentTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(status="VALIDEE")
        args = [
            self.sequence.chapter.matiere.id,
            self.sequence.chapter.id,
            self.sequence.id,
        ]
        self.sequence_url = reverse("teacher_catalogue_sequence", args=args)
        self.assign_url = reverse("teacher_catalogue_assign", args=args)

    def test_teacher_assigns_a_sequence_to_own_class(self):
        self.login(self.teacher)
        response = self.client.post(self.assign_url, {"classe": self.classe.id})
        self.assertRedirects(response, self.sequence_url)
        self.assertIn(self.sequence, self.classe.sequences.all())

    def test_teacher_cannot_assign_to_another_teachers_class(self):
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        self.login(self.teacher)
        response = self.client.post(self.assign_url, {"classe": other.id})
        self.assertEqual(response.status_code, 404)
        self.assertNotIn(self.sequence, other.sequences.all())

    def test_assigning_twice_keeps_a_single_link(self):
        self.login(self.teacher)
        self.client.post(self.assign_url, {"classe": self.classe.id})
        response = self.client.post(self.assign_url, {"classe": self.classe.id})
        self.assertRedirects(response, self.sequence_url)
        self.assertEqual(
            self.classe.sequences.filter(pk=self.sequence.pk).count(),
            1,
        )

    def test_a_draft_sequence_cannot_be_assigned(self):
        draft = self.make_sequence(status="EN_COURS", name="Brouillon")
        url = reverse(
            "teacher_catalogue_assign",
            args=[draft.chapter.matiere.id, draft.chapter.id, draft.id],
        )
        self.login(self.teacher)
        response = self.client.post(url, {"classe": self.classe.id})
        self.assertEqual(response.status_code, 404)
        self.assertNotIn(draft, self.classe.sequences.all())

    def test_the_sequence_page_offers_only_the_teachers_classes(self):
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        self.login(self.teacher)
        response = self.client.get(self.sequence_url)
        self.assertContains(response, "Affecter cette séquence")
        self.assertContains(response, self.classe.name)
        self.assertNotContains(response, other.name)
        self.assertContains(response, self.assign_url)

    def test_the_sequence_page_preselects_the_class_came_from(self):
        self.login(self.teacher)
        response = self.client.get(self.sequence_url, {"classe": self.classe.id})
        self.assertContains(response, f'<option value="{self.classe.id}" selected>')
        self.assertContains(
            response,
            reverse("class_sequences", args=[self.classe.id]),
        )
        self.assertContains(response, f"{self.assign_url}?classe={self.classe.id}")

    def test_another_teachers_class_is_ignored_in_the_preselect(self):
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        self.login(self.teacher)
        response = self.client.get(self.sequence_url, {"classe": other.id})
        self.assertContains(response, "Affecter cette séquence")
        self.assertNotContains(response, other.name)

    def test_assigning_from_a_class_keeps_the_class_context(self):
        self.login(self.teacher)
        url = f"{self.assign_url}?classe={self.classe.id}"
        response = self.client.post(url, {"classe": self.classe.id})
        self.assertRedirects(response, f"{self.sequence_url}?classe={self.classe.id}")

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