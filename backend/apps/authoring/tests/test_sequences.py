"""Designer workshop: sequences, sessions, quizzes, activity proposals."""


from django.urls import reverse

from apps.pedagogy.models import Activity, Sequence, Session
from apps.regulation.models import ReviewAction
from apps.testing import RevisetechTestCase

from .helpers import INTENTION


class SequenceTests(RevisetechTestCase):
    def test_review_history_is_collapsed_by_default(self):
        sequence = self.make_sequence(status="SUBMITTED")
        ReviewAction.objects.create(
            sequence=sequence,
            user=self.regulator,
            action_type="SUBMIT_CONTENT",
            reason="OTHER",
            comment="Soumission initiale.",
        )
        self.login(self.designer)

        response = self.client.get(
            reverse("manage_sequence", args=[sequence.id])
        )

        self.assertContains(response, "Historique des révisions")
        self.assertContains(response, 'data-bs-target="#collapseReviewHistory"')
        self.assertContains(response, 'aria-expanded="false"')
        self.assertContains(response, 'id="collapseReviewHistory" class="collapse"')
        self.assertNotContains(response, 'id="collapseReviewHistory" class="collapse show"')
        self.assertContains(response, "Soumission initiale.")

    def test_designer_creates_a_draft_sequence(self):
        self.login(self.designer)
        self.client.post(
            reverse("designer_dashboard"), {"name": "Codage", "chapter": self.chapter.id}
        )
        sequence = Sequence.objects.get(name="Codage")
        self.assertEqual(sequence.creator, self.designer)
        self.assertEqual(sequence.status, "DRAFT")

    def test_designer_cannot_open_someone_elses_sequence(self):
        sequence = self.make_sequence(creator=self.other_designer)
        self.login(self.designer)
        response = self.client.get(reverse("manage_sequence", args=[sequence.id]))
        self.assertEqual(response.status_code, 404)

    def test_saving_the_intention_keeps_the_draft_status(self):
        sequence = self.make_sequence()
        self.login(self.designer)
        self.client.post(
            reverse("manage_sequence", args=[sequence.id]), {**INTENTION, "save_intention": "1"}
        )
        sequence.refresh_from_db()
        self.assertEqual(sequence.status, "DRAFT")
        self.assertEqual(sequence.tags, "binaire, logique")

    def test_the_new_session_modal_announces_no_notification(self):
        sequence = self.make_sequence()
        self.login(self.designer)
        response = self.client.get(reverse("manage_sequence", args=[sequence.id]))
        self.assertContains(response, "Nouvelle séance")
        self.assertNotContains(response, "sera notifié au régulateur")

    def test_a_draft_sequence_links_to_its_prompt_guide(self):
        sequence = self.make_sequence()
        self.login(self.designer)
        response = self.client.get(reverse("manage_sequence", args=[sequence.id]))
        self.assertContains(
            response,
            f'href="{reverse("session_construction_guide", args=[sequence.id])}"',
        )

    def test_a_submitted_sequence_hides_the_prompt_guide(self):
        sequence = self.make_sequence(status="SUBMITTED")
        self.login(self.designer)
        response = self.client.get(reverse("manage_sequence", args=[sequence.id]))
        self.assertNotContains(
            response,
            reverse("session_construction_guide", args=[sequence.id]),
        )

    def test_draft_sequence_can_be_deleted(self):
        sequence = self.make_sequence()
        self.login(self.designer)
        self.client.post(reverse("delete_sequence", args=[sequence.id]))
        self.assertFalse(Sequence.objects.filter(id=sequence.id).exists())

    def test_sequence_under_review_cannot_be_deleted(self):
        sequence = self.make_sequence(status="SUBMITTED")
        self.login(self.designer)
        self.client.post(reverse("delete_sequence", args=[sequence.id]))
        self.assertTrue(Sequence.objects.filter(id=sequence.id).exists())


class SessionTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(status="DRAFT")
        self.first = self.make_session(self.sequence, order=1)
        self.second = self.make_session(self.sequence, order=2)
        self.third = self.make_session(self.sequence, order=3)
        self.login(self.designer)

    def test_adding_a_session_takes_the_next_number_and_flags_the_sequence(self):
        self.client.post(
            reverse("manage_sequence", args=[self.sequence.id]),
            {"add_session": "1", "name": "Bilan", "objective": ""},
        )
        self.assertEqual(Session.objects.get(name="Bilan").order, 4)
        self.sequence.refresh_from_db()
        self.assertTrue(self.sequence.has_unreviewed_changes)

    def test_deleting_a_session_renumbers_the_others(self):
        self.client.post(reverse("delete_session", args=[self.first.id]))
        orders = list(self.sequence.sessions.values_list("name", "order"))
        self.assertEqual(orders, [("Séance 2", 1), ("Séance 3", 2)])

    def test_validated_session_cannot_be_deleted(self):
        self.first.is_validated = True
        self.first.save()
        self.client.post(reverse("delete_session", args=[self.first.id]))
        self.assertTrue(Session.objects.filter(id=self.first.id).exists())

    def test_the_sequence_page_shows_sessions_as_editable_cards(self):
        response = self.client.get(
            reverse("manage_sequence", args=[self.sequence.id])
        )

        self.assertContains(response, "session-grid")
        self.assertContains(response, "stretched-link")       
        self.assertNotContains(response, "<table")
        self.assertContains(response, "Séance 1")
        self.assertContains(response, 'name="session_ids"')
        self.assertContains(response, reverse("edit_session", args=[self.first.id]))
        self.assertContains(response, reverse("manage_session", args=[self.first.id]))

    def test_other_designer_cannot_delete_a_session(self):
        self.login(self.other_designer)
        response = self.client.post(reverse("delete_session", args=[self.first.id]))
        self.assertEqual(response.status_code, 404)

    def test_moving_a_session_swaps_it_with_its_neighbour(self):
        """Report 3.2: swapping numbers violates the uniqueness constraint."""
        self.client.post(reverse("move_session", args=[self.second.id, "up"]))
        self.first.refresh_from_db()
        self.second.refresh_from_db()
        self.assertEqual((self.second.order, self.first.order), (1, 2))

    def test_session_edit_stores_movement_and_postponement_flags(self):
        url = reverse("edit_session", args=[self.first.id])

        self.client.post(url, {"name": self.first.name, "objective": ""})
        self.first.refresh_from_db()
        self.assertFalse(self.first.is_movable)
        self.assertFalse(self.first.is_postponable)

        self.client.post(
            url,
            {
                "name": self.first.name,
                "objective": "",
                "is_movable": "on",
                "is_postponable": "on",
            },
        )
        self.first.refresh_from_db()
        self.assertTrue(self.first.is_movable)
        self.assertTrue(self.first.is_postponable)

    def test_the_new_session_modal_puts_the_two_switches_on_one_row(self):
        response = self.client.get(
            reverse("manage_sequence", args=[self.sequence.id])
        )

        self.assertContains(response, 'class="row g-2 mb-3"')
        self.assertContains(response, 'id="id_is_movable"')
        self.assertContains(response, 'id="id_is_postponable"')
        self.assertContains(response, "Séance déplaçable")
        self.assertContains(response, "Séance reportable")


class ValidatedSequenceReadOnlyTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence, self.session, self.quiz = self.make_published_quiz()
        self.question = self.quiz.questions.get()
        self.login(self.designer)

    def test_the_session_page_hides_edit_actions(self):
        response = self.client.get(
            reverse("manage_session", args=[self.sequence.id, self.session.id])
        )

        self.assertContains(response, "consultation seule")
        self.assertNotContains(response, reverse("edit_activity", args=[self.quiz.id]))
        self.assertNotContains(
            response,
            reverse("manage_quiz_questions", args=[self.quiz.id]),
        )
        self.assertNotContains(response, 'id="addActivityModal"')

    def test_a_validated_session_opens_its_activities_for_reading(self):
        response = self.client.get(
            reverse("manage_session", args=[self.sequence.id, self.session.id])
        )

        activity_url = reverse("activity_detail", args=[self.quiz.id])
        self.assertContains(response, activity_url)

        detail = self.client.get(activity_url)
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, self.quiz.title)

    def test_the_sequence_page_hides_session_editing(self):
        response = self.client.get(reverse("manage_sequence", args=[self.sequence.id]))

        self.assertNotContains(response, reverse("edit_session", args=[self.session.id]))
        self.assertNotContains(response, 'id="addSessionModal"')
        self.assertContains(
            response,
            reverse("create_variant", args=[self.sequence.id]),
        )

    def test_creating_an_activity_in_a_validated_session_is_refused(self):
        response = self.client.post(
            reverse("manage_session", args=[self.session.id]),
            {"title": "Activité ajoutée", "activity_type": "COURSE", "content": "Contenu"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Activity.objects.filter(title="Activité ajoutée").exists())

    def test_editing_the_sequence_or_adding_a_session_is_refused(self):
        intention = self.client.post(
            reverse("manage_sequence", args=[self.sequence.id]),
            {
                "save_intention": "1",
                "tags": "modifié",
                "objectives": "Objectif modifié",
                "modalities": "Modalité modifiée",
            },
        )
        add_session = self.client.post(
            reverse("manage_sequence", args=[self.sequence.id]),
            {"add_session": "1", "name": "Nouvelle séance", "objective": ""},
        )

        self.sequence.refresh_from_db()
        self.assertEqual(intention.status_code, 302)
        self.assertEqual(add_session.status_code, 302)
        self.assertEqual(self.sequence.tags, "")
        self.assertFalse(
            self.sequence.sessions.filter(name="Nouvelle séance").exists()
        )

    def test_adding_a_question_to_a_validated_quiz_is_refused(self):
        response = self.client.post(
            reverse("manage_quiz_questions", args=[self.quiz.id]),
            {
                "text": "Nouvelle question",
                "order": 2,
                "choice_1": "Oui",
                "choice_2": "Non",
                "choice_3": "",
                "choice_4": "",
                "correct_choice": "1",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.quiz.questions.count(), 1)

    def test_question_pages_and_deletion_are_refused(self):
        for name, args in (
            ("manage_quiz_questions", [self.quiz.id]),
            ("manage_question_choices", [self.question.id]),
        ):
            with self.subTest(name=name):
                response = self.client.get(reverse(name, args=args))
                self.assertEqual(response.status_code, 302)

        delete = self.client.post(
            reverse("delete_question", args=[self.question.id])
        )

        self.assertEqual(delete.status_code, 302)
        self.assertTrue(
            self.quiz.questions.filter(pk=self.question.pk).exists()
        )   


class ForkViewTests(RevisetechTestCase):
    def test_designer_forks_a_validated_sequence(self):
        original = self.make_sequence(status="VALIDATED")
        self.make_session(original)
        self.login(self.designer)

        response = self.client.post(reverse("create_variant", args=[original.id]))

        variant = original.variants.get()
        self.assertRedirects(response, reverse("manage_sequence", args=[variant.id]))
        self.assertEqual(variant.creator, self.designer)
        self.assertEqual(variant.status, "DRAFT")

    def test_any_designer_can_fork_a_validated_sequence(self):
        original = self.make_sequence(status="VALIDATED")
        self.login(self.other_designer)

        response = self.client.post(reverse("create_variant", args=[original.id]))

        variant = original.variants.get()
        self.assertRedirects(response, reverse("manage_sequence", args=[variant.id]))
        self.assertEqual(variant.creator, self.other_designer)

    def test_designer_cannot_fork_a_draft(self):
        original = self.make_sequence(status="DRAFT")
        self.login(self.designer)

        response = self.client.post(reverse("create_variant", args=[original.id]))

        self.assertRedirects(response, reverse("designer_dashboard"))
        self.assertFalse(original.variants.exists())

    def test_validated_sequence_page_offers_the_variant_button(self):
        original = self.make_sequence(status="VALIDATED")
        self.login(self.designer)

        response = self.client.get(reverse("manage_sequence", args=[original.id]))

        self.assertContains(response, reverse("create_variant", args=[original.id]))

    def test_draft_sequence_page_has_no_variant_button(self):
        original = self.make_sequence(status="DRAFT")
        self.login(self.designer)

        response = self.client.get(reverse("manage_sequence", args=[original.id]))

        self.assertNotContains(response, reverse("create_variant", args=[original.id]))


class DesignerValidatedTests(RevisetechTestCase):
    def test_validated_page_splits_own_and_other_sequences_by_chapter(self):
        mine = self.make_sequence(name="Ma séquence validée", status="VALIDATED")
        self.make_session(mine, name="Séance validée")
        self.make_sequence(
            name="Autre séquence validée",
            status="VALIDATED",
            creator=self.other_designer,
        )
        self.make_sequence(name="Brouillon")

        self.login(self.designer)
        response = self.client.get(reverse("designer_validated"))

        self.assertContains(response, "Ma séquence validée")
        self.assertContains(response, "Autre séquence validée")
        self.assertNotContains(response, "Brouillon")
        self.assertContains(response, self.chapter.name)
        self.assertContains(response, "stretched-link", count=2)        

    def test_only_other_designers_cards_show_the_author_in_a_pill(self):
        self.designer.first_name = "Ada"
        self.designer.save()
        self.other_designer.first_name = "Bob"
        self.other_designer.save()
        self.make_sequence(name="Ma séquence validée", status="VALIDATED")
        self.make_sequence(
            name="Autre séquence validée",
            status="VALIDATED",
            creator=self.other_designer,
        )
        self.login(self.designer)

        response = self.client.get(reverse("designer_validated"))

        self.assertNotContains(response, "Ada")
        self.assertContains(response, "Bob")
        self.assertContains(
            response,
            '<span class="badge rounded-pill bg-light text-body border">',
            count=1,
        )

    def test_the_breadcrumbs_go_straight_from_home_to_validated_sequences(self):
        self.login(self.designer)

        response = self.client.get(reverse("designer_validated"))

        self.assertEqual(
            [crumb["label"] for crumb in response.context["breadcrumbs"]],
            ["Accueil", "Séquences validées"],
        )

    def test_validated_page_is_closed_to_teachers(self):
        self.login(self.teacher)
        response = self.client.get(reverse("designer_validated"))
        self.assertEqual(response.status_code, 403)

    def test_a_validated_sequence_returns_to_the_validated_list(self):
        sequence = self.make_sequence(status="VALIDATED")
        self.login(self.designer)

        response = self.client.get(
            reverse("manage_sequence", args=[sequence.id])
        )

        self.assertContains(
            response,
            f'href="{reverse("designer_validated")}"',
        )

    def test_a_draft_sequence_still_returns_to_the_atelier(self):
        sequence = self.make_sequence(status="DRAFT")
        self.login(self.designer)

        response = self.client.get(
            reverse("manage_sequence", args=[sequence.id])
        )

        self.assertContains(
            response,
            f'href="{reverse("designer_dashboard")}"',
        )

    def test_validated_page_links_to_the_other_sequences_page(self):
        self.login(self.designer)

        response = self.client.get(reverse("designer_validated"))

        self.assertContains(response, reverse("designer_other_sequences"))


class DesignerAtelierTests(RevisetechTestCase):
    def test_the_atelier_shows_each_session_inside_its_sequence(self):
        sequence = self.make_sequence(name="Ma séquence")
        self.make_session(sequence, name="Séance dans la carte")

        self.login(self.designer)
        response = self.client.get(reverse("designer_dashboard"))

        self.assertContains(response, "Ma séquence")
        self.assertContains(response, "Séance dans la carte")
        self.assertContains(response, "stretched-link")

    def test_the_atelier_shows_the_work_progress_of_a_sequence(self):
        sequence = self.make_sequence(name="Séquence en cours")
        ready = self.make_session(sequence, order=1, name="Séance prête")
        self.make_quiz(ready, title="Quiz de la séance")
        self.make_session(sequence, order=2, name="Séance à remplir")
        self.login(self.designer)

        response = self.client.get(reverse("designer_dashboard"))

        self.assertContains(response, "1/2")
        self.assertContains(response, "50 %")
        self.assertContains(response, "En cours : Séance à remplir")
        self.assertContains(response, "progress-bar")

    def test_a_sequence_with_every_session_filled_is_terminée(self):
        sequence = self.make_sequence(name="Séquence prête")
        ready = self.make_session(sequence, order=1, name="Séance prête")
        self.make_quiz(ready, title="Quiz de la séance")
        self.login(self.designer)

        response = self.client.get(reverse("designer_dashboard"))

        self.assertContains(response, "1/1")
        self.assertContains(response, "100 %")
        self.assertContains(response, "Terminé")
        self.assertContains(response, "Toutes les séances sont prêtes.")

    def test_the_atelier_shows_chapter_tabs_with_the_total_counter(self):
        self.make_sequence(name="Séquence alpha")
        other_chapter = self.subject.chapters.create(name="Chapitre 2")
        self.make_sequence(name="Séquence beta", chapter=other_chapter)
        self.login(self.designer)

        response = self.client.get(reverse("designer_dashboard"))

        self.assertContains(response, 'data-bs-toggle="pill"', count=2)
        self.assertContains(response, "Chapitre 1")
        self.assertContains(response, "Chapitre 2")
        self.assertContains(response, "tab-content")

    def test_the_atelier_hides_other_designers_sequences_and_links_the_other_page(self):
        self.make_sequence(name="Ma séquence")
        self.make_sequence(name="Séquence voisine", creator=self.other_designer)
        self.login(self.designer)

        response = self.client.get(reverse("designer_dashboard"))

        self.assertContains(response, "Ma séquence")
        self.assertNotContains(response, "Séquence voisine")
        self.assertNotContains(response, "Mes séquences")
        self.assertContains(response, reverse("designer_other_sequences"))

    def test_the_atelier_hides_validated_sequences(self):
        self.make_sequence(name="Séquence validée", status="VALIDATED")
        self.login(self.designer)

        response = self.client.get(reverse("designer_dashboard"))

        self.assertNotContains(response, "Séquence validée")

    def test_the_atelier_shows_submitted_sequences_in_a_separate_accordion(self):
        self.make_sequence(name="Séquence soumise", status="SUBMITTED")
        self.make_sequence(name="Séquence en cours", status="DRAFT")
        self.login(self.designer)

        response = self.client.get(reverse("designer_dashboard"))

        self.assertContains(response, "Séquence soumise")
        self.assertContains(response, "Séquence en cours")
        self.assertContains(response, "Séquences soumises")
        self.assertContains(response, 'data-bs-target="#submitted-sequences-body"')


class DesignerOtherSequencesTests(RevisetechTestCase):
    def test_other_page_lists_submitted_and_in_progress_from_others(self):
        self.make_sequence(
            name="Soumise autre",
            status="SUBMITTED",
            creator=self.other_designer,
        )
        self.make_sequence(
            name="En cours autre",
            status="DRAFT",
            creator=self.other_designer,
        )
        self.make_sequence(
            name="Validée autre",
            status="VALIDATED",
            creator=self.other_designer,
        )
        self.make_sequence(name="Ma séquence", status="DRAFT")
        self.login(self.designer)

        response = self.client.get(reverse("designer_other_sequences"))

        self.assertContains(response, "Soumise autre")
        self.assertContains(response, "En cours autre")
        self.assertNotContains(response, "Validée autre")
        self.assertNotContains(response, "Ma séquence")