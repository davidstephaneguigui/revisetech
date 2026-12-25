"""Regulator validation: content, rejection, second review."""

from django.urls import reverse

from apps.classroom.models import Classe
from apps.regulation.models import ReviewAction
from apps.testing import RevisetechTestCase

JUSTIFICATION = {"reason": "ERROR", "comment": "Objectifs à préciser."}

class RejectionTests(RevisetechTestCase):
    def setUp(self):
        self.sequence = self.make_sequence(status="SUBMITTED")
        self.url = reverse("reject_sequence", args=[self.sequence.id])
        self.login(self.regulator2)

    def test_rejection_without_comment_is_refused(self):
        self.client.post(self.url, {"reason": "ERROR", "comment": ""})
        self.sequence.refresh_from_db()
        self.assertEqual(self.sequence.status, "SUBMITTED")
        self.assertEqual(ReviewAction.objects.count(), 0)

    def test_rejection_archives_the_sequence_and_is_logged(self):
        self.client.post(self.url, JUSTIFICATION)
        self.sequence.refresh_from_db()
        self.assertEqual(self.sequence.status, "ARCHIVED")
        action = ReviewAction.objects.get()
        self.assertEqual(action.action_type, "REJECT_CONTENT")
        self.assertEqual(action.user, self.regulator2)
        self.assertEqual(action.sequence, self.sequence)

    def test_rejection_records_the_archive_metadata(self):
        self.client.post(self.url, JUSTIFICATION)
        self.sequence.refresh_from_db()
        self.assertIsNotNone(self.sequence.archived_at)
        self.assertEqual(self.sequence.archive_reason, "REJETEE")

    def test_only_submitted_sequences_can_be_rejected(self):
        validated = self.make_sequence(status="VALIDATED")
        self.client.post(reverse("reject_sequence", args=[validated.id]), JUSTIFICATION)
        validated.refresh_from_db()
        self.assertEqual(validated.status, "VALIDATED")


class InvalidationTests(RevisetechTestCase):
    def invalidate(self, sequence, data=JUSTIFICATION):
        self.login(self.regulator2)
        self.client.post(reverse("invalidate_sequence", args=[sequence.id]), data)
        sequence.refresh_from_db()
        return sequence

    def test_validated_content_goes_back_to_work(self):
        sequence = self.invalidate(self.make_sequence(status="VALIDATED"))
        self.assertEqual(sequence.status, "DRAFT")
        self.assertEqual(ReviewAction.objects.get().action_type, "INVALIDATE_CONTENT")

    def test_invalidation_needs_a_comment(self):
        sequence = self.invalidate(
            self.make_sequence(status="VALIDATED"), {"reason": "OTHER", "comment": ""}
        )
        self.assertEqual(sequence.status, "VALIDATED")
        self.assertFalse(ReviewAction.objects.exists())

    def test_sequence_in_progress_is_not_touched(self):
        sequence = self.invalidate(self.make_sequence(status="DRAFT"))
        self.assertEqual(sequence.status, "DRAFT")
        self.assertFalse(ReviewAction.objects.exists())

    def test_archived_sequence_cannot_be_invalidated(self):
        sequence = self.invalidate(self.make_sequence(status="ARCHIVED"))
        self.assertEqual(sequence.status, "ARCHIVED")


class ContentValidationTests(RevisetechTestCase):
    def test_designer_submits_own_content(self):
        sequence = self.make_sequence(status="DRAFT")
        session = self.make_session(sequence)
        self.make_quiz(session)
        self.login(self.designer)
        self.client.post(reverse("submit_content", args=[sequence.id]))
        sequence.refresh_from_db()
        self.assertEqual(sequence.status, "SUBMITTED")

    def test_designer_cannot_submit_someone_elses_content(self):
        sequence = self.make_sequence(status="DRAFT")
        self.login(self.other_designer)
        response = self.client.post(reverse("submit_content", args=[sequence.id]))
        self.assertEqual(response.status_code, 404)

    def test_regulator_validates_content_and_is_recorded(self):
        sequence = self.make_sequence(status="SUBMITTED")
        self.login(self.regulator2)
        self.client.post(
            reverse("validate_content", args=[sequence.id]), {"regulator_comment": "Très bien."}
        )
        sequence.refresh_from_db()
        self.assertEqual(sequence.status, "VALIDATED")
        self.assertEqual(sequence.first_regulator, self.regulator2)
        self.assertEqual(sequence.regulator_comment, "Très bien.")

    def test_draft_content_cannot_be_validated(self):
        sequence = self.make_sequence(status="DRAFT")
        self.login(self.regulator2)
        self.client.post(reverse("validate_content", args=[sequence.id]))
        sequence.refresh_from_db()
        self.assertEqual(sequence.status, "DRAFT")


class SecondReviewTests(RevisetechTestCase):
    def setUp(self):
        self.sequence = self.make_sequence(status="SUBMITTED")
        self.sequence.regulator_comment = "Premier avis."
        self.sequence.save()
        self.url = reverse("validate_content", args=[self.sequence.id])

    def ask_for_second_review(self):
        self.login(self.regulator2)
        self.client.post(reverse("request_second_review", args=[self.sequence.id]))
        self.sequence.refresh_from_db()

    def test_first_regulator_cannot_give_the_second_opinion(self):
        self.ask_for_second_review()

        self.client.post(self.url, {"regulator_comment": "Je confirme."})
        self.sequence.refresh_from_db()
        self.assertEqual(self.sequence.status, "SUBMITTED")
        self.assertTrue(self.sequence.needs_second_review)
        self.assertEqual(self.sequence.regulator_comment, "Premier avis.")

    def test_another_regulator_gives_the_second_opinion(self):
        self.ask_for_second_review()

        self.login(self.regulator3)
        self.client.post(self.url, {"regulator_comment": "D'accord."})
        self.sequence.refresh_from_db()
        self.assertEqual(self.sequence.status, "VALIDATED")
        self.assertFalse(self.sequence.needs_second_review)
        self.assertIn("Premier avis.", self.sequence.regulator_comment)
        self.assertIn("D'accord.", self.sequence.regulator_comment)

    def test_author_regulator_cannot_ask_for_a_second_review(self):
        sequence = self.make_sequence(status="SUBMITTED", creator=self.regulator)

        self.login(self.regulator)
        self.client.post(reverse("request_second_review", args=[sequence.id]))

        sequence.refresh_from_db()
        self.assertFalse(sequence.needs_second_review)
        self.assertIsNone(sequence.first_regulator)
        self.assertFalse(
            ReviewAction.objects.filter(action_type="REQUEST_SECOND_REVIEW").exists()
        )

    def test_regulator_cannot_validate_own_sequence(self):
        sequence = self.make_sequence(status="SUBMITTED", creator=self.regulator)

        self.login(self.regulator)
        self.client.post(
            reverse("validate_content", args=[sequence.id]),
            {"regulator_comment": "Je valide."},
        )

        sequence.refresh_from_db()
        self.assertEqual(sequence.status, "SUBMITTED")
        self.assertFalse(
            ReviewAction.objects.filter(action_type="VALIDATE_CONTENT").exists()
        )


class RegulatorPagesTests(RevisetechTestCase):
    def test_the_regulator_urls_use_the_requested_slugs(self):
        self.assertEqual(reverse("regulator_space_home"), "/regulation/")
        self.assertEqual(reverse("regulator_to_validate"), "/regulation/tovalidate/")
        self.assertEqual(reverse("regulator_validated"), "/regulation/validated/")
        self.assertEqual(reverse("regulator_results"), "/regulation/results/")

    def test_the_section_breadcrumbs_link_to_the_regulator_home(self):
        self.login(self.regulator2)
        for name, label in (
            ("regulator_to_validate", "À valider"),
            ("regulator_validated", "Séquences validées"),
        ):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                crumbs = response.context["breadcrumbs"]
                self.assertEqual([crumb["label"] for crumb in crumbs], ["Accueil", label])
                self.assertEqual(crumbs[0]["url"], reverse("regulator_space_home"))
                self.assertNotContains(response, "Espace Régulateur")

    def test_the_second_review_queue_lists_submitted_requests(self):
        sequence = self.make_sequence(status="SUBMITTED", name="Second avis")
        sequence.needs_second_review = True
        sequence.save(update_fields=["needs_second_review"])
        self.login(self.regulator2)

        response = self.client.get(reverse("regulator_to_validate"))

        self.assertContains(response, "Demandes de second avis (1)")
        self.assertContains(response, "Second avis")

    def test_the_second_review_is_a_cartouche_of_the_to_validate_page(self):
        sequence = self.make_sequence(status="SUBMITTED", name="Avis demandé")
        sequence.needs_second_review = True
        sequence.save(update_fields=["needs_second_review"])
        self.login(self.regulator2)

        to_validate = self.client.get(reverse("regulator_to_validate"))
        validated = self.client.get(reverse("regulator_validated"))

        self.assertContains(to_validate, "Demandes de second avis (1)")
        self.assertContains(to_validate, "Avis demandé")
        self.assertNotContains(validated, "Avis demandé")

    def test_the_queue_pages_use_pill_tabs(self):
        self.make_sequence(status="SUBMITTED", name="Séquence soumise")
        self.make_sequence(status="VALIDATED", name="Séquence validée")
        self.login(self.regulator2)

        for name in ("regulator_to_validate", "regulator_validated"):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertContains(response, "nav-pills")
                self.assertContains(response, 'data-bs-toggle="pill"')

    def test_the_regulator_results_page_is_open_and_protected(self):
        self.login(self.regulator2)
        response = self.client.get(reverse("regulator_results"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Suivi des apprentissages")

        self.login(self.student)
        self.assertEqual(
            self.client.get(reverse("regulator_results")).status_code,
            403,
        )

    def test_old_regulator_dashboards_redirect_to_their_pages(self):
        self.login(self.regulator2)
        for suffix, target in (
            ("review/", "regulator_to_validate"),
            ("publishing/", "regulator_validated"),
        ):
            with self.subTest(suffix=suffix):
                response = self.client.get(f"/regulation/{suffix}")
                self.assertEqual(response.status_code, 301)
                self.assertEqual(response["Location"], reverse(target))

    def test_the_exam_breadcrumb_links_to_the_section_and_home(self):
        sequence = self.make_sequence(status="VALIDATED", name="Validée")
        self.login(self.regulator2)

        response = self.client.get(
            reverse("regulator_sequence_exam", args=[sequence.id]),
            {"type": "validated"},
        )

        crumbs = response.context["breadcrumbs"]
        self.assertEqual(
            [crumb["label"] for crumb in crumbs],
            ["Accueil", "Séquences validées", "Validée"],
        )
        self.assertEqual(crumbs[0]["url"], reverse("regulator_space_home"))
        self.assertEqual(crumbs[1]["url"], reverse("regulator_validated"))
        self.assertNotContains(response, "Espace Régulateur")
     
    def test_exam_page_opens_for_regulator(self):
        sequence = self.make_sequence(status="SUBMITTED")
        self.login(self.regulator2)
        response = self.client.get(reverse("regulator_sequence_exam", args=[sequence.id]))
        self.assertEqual(response.status_code, 200)

    def test_exam_and_compare_pages_are_closed_to_students(self):
        sequence = self.make_sequence(status="SUBMITTED")
        self.login(self.student)
        for url_name in ("regulator_sequence_exam", "compare_sequences"):
            with self.subTest(page=url_name):
                response = self.client.get(reverse(url_name, args=[sequence.id]))
                self.assertEqual(response.status_code, 403)

    def test_compare_search_finds_sequences_by_tag(self):
        first = self.make_sequence(name="Binaire")
        other = self.make_sequence(name="Autre séquence")
        other.tags = "logique, SIN"
        other.save()
        self.login(self.regulator2)
        response = self.client.get(
            reverse("compare_sequences", args=[first.id]), {"q": "logique"}
        )
        self.assertEqual(list(response.context["other_sequences"]), [other])

    def test_chapter_detail_page_opens(self):
        """Report 3.10: the regulator_chapter_detail.html template does not exist."""
        self.login(self.regulator2)
        response = self.client.get(reverse("regulator_chapter_detail", args=[self.chapter.id]))
        self.assertEqual(response.status_code, 200)

    def test_the_pending_sequences_are_shown_in_a_grid_with_counts(self):
        sequence = self.make_sequence(
            status="SUBMITTED",
            name="Séquence à valider",
        )
        first = self.make_session(sequence, order=1, name="Séance 1")
        second = self.make_session(sequence, order=2, name="Séance 2")
        self.make_quiz(first, title="Quiz 1")
        self.make_quiz(first, title="Quiz 2")
        self.make_quiz(second, title="Quiz 3")
        self.login(self.regulator2)

        response = self.client.get(reverse("regulator_to_validate"))

        self.assertContains(response, "row-cols-lg-4")
        self.assertContains(response, "2 séances")
        self.assertContains(response, "3 activités")

    def test_the_published_sequences_show_the_number_of_prescribed_classes(self):
        sequence = self.make_sequence(
            status="VALIDATED",
            name="Séquence publiée",
        )
        second = Classe.objects.create(
            name="Terminale Z",
            level="Terminale",
            specialty="STI2D",
            main_teacher=self.teacher,
        )
        self.classe.sequences.add(sequence)
        second.sequences.add(sequence)
        self.login(self.regulator2)

        response = self.client.get(reverse("regulator_validated"))

        self.assertContains(response, "row-cols-lg-4")
        self.assertContains(response, "Prescrit à 2 classes")