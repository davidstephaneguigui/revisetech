"""Atelier du concepteur : séquences, séances, quiz, propositions d'activités."""

import tempfile
from unittest import expectedFailure

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.authoring.models import ActivityProposal
from apps.authoring.prompts import PROMPTS, prompt_text
from apps.classroom.models import ActivitySelection
from apps.classroom.utils import can_student_access_activity
from apps.learning.models import Result
from apps.pedagogy.models import Activity, Sequence, Session, SessionActivity
from apps.testing import RevisetechTestCase

INTENTION = {
    "tags": "binaire, logique",
    "objectives": "Convertir un nombre du décimal vers le binaire.",
    "modalities": "Deux séances en début d'année.",
    # Formulaires des séances prévisionnelles : aucun ici
    "planned_sessions-TOTAL_FORMS": "0",
    "planned_sessions-INITIAL_FORMS": "0",
}


class SequenceTests(RevisetechTestCase):
    def test_designer_creates_a_draft_sequence(self):
        self.login(self.designer)
        self.client.post(
            reverse("designer_dashboard"), {"name": "Codage", "chapter": self.chapter.id}
        )
        sequence = Sequence.objects.get(name="Codage")
        self.assertEqual(sequence.creator, self.designer)
        self.assertEqual(sequence.status, "EN_COURS")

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
        self.assertEqual(sequence.status, "EN_COURS")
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
        sequence = self.make_sequence(status="SOUMISE")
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
        sequence = self.make_sequence(status="SOUMISE")
        self.login(self.designer)
        self.client.post(reverse("delete_sequence", args=[sequence.id]))
        self.assertTrue(Sequence.objects.filter(id=sequence.id).exists())


class SessionTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(status="EN_COURS")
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

    def test_other_designer_cannot_delete_a_session(self):
        self.login(self.other_designer)
        response = self.client.post(reverse("delete_session", args=[self.first.id]))
        self.assertEqual(response.status_code, 404)

    def test_moving_a_session_swaps_it_with_its_neighbour(self):
        """Rapport 3.2 : l'échange des numéros enfreint la contrainte d'unicité."""
        self.client.post(reverse("move_session", args=[self.second.id, "up"]))
        self.first.refresh_from_db()
        self.second.refresh_from_db()
        self.assertEqual((self.second.order, self.first.order), (1, 2))


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix="revisetech-tests-"))
class ActivityAndQuizTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(status="EN_COURS")
        self.session = self.make_session(self.sequence)
        self.login(self.designer)

    def test_designer_adds_an_activity_to_a_session(self):
        self.client.post(
            reverse("manage_session", args=[self.session.id]),
            {"title": "Cours sur le binaire", "activity_type": "COURSE", "content": "…"},
        )
        activity = Activity.objects.get(title="Cours sur le binaire")
        self.assertEqual(list(activity.sessions.all()), [self.session])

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

    @expectedFailure
    def test_html_file_upload_is_refused(self):
        """Rapport 2.6 : le type des fichiers envoyés n'est pas contrôlé."""
        page = SimpleUploadedFile(
            "piege.html", b"<script>alert(1)</script>", content_type="text/html"
        )
        self.client.post(
            reverse("manage_session", args=[self.session.id]),
            {"title": "Fichier piégé", "activity_type": "COURSE", "file_upload": page},
        )
        self.assertFalse(Activity.objects.filter(title="Fichier piégé").exists())

    def test_editing_a_published_activity_flags_the_sequence_for_review(self):
        """Rapport 3.9 : un contenu publié se modifie sans nouvelle relecture."""
        sequence, session, quiz = self.make_published_quiz()
        self.client.post(
            reverse("edit_activity", args=[quiz.id]),
            {"title": "Titre modifié après publication", "activity_type": "QUIZ"},
        )
        sequence.refresh_from_db()
        self.assertTrue(sequence.has_unreviewed_changes)

    def test_editing_a_shared_activity_flags_every_sequence(self):
        first_sequence, first_session, quiz = self.make_published_quiz()
        second_sequence = self.make_sequence(
            status="VALIDEE",
            name="Séquence partagée",
        )
        self.make_session(second_sequence).activities.add(quiz)

        self.client.post(
            reverse("edit_activity", args=[quiz.id]),
            {"title": "Titre partagé", "activity_type": "QUIZ"},
        )

        first_sequence.refresh_from_db()
        second_sequence.refresh_from_db()
        self.assertTrue(first_sequence.has_unreviewed_changes)
        self.assertTrue(second_sequence.has_unreviewed_changes)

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
        

class ProposalTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        sequence, self.session, _ = self.make_published_quiz()
        self.local = Activity.objects.create(
            title="Exercice maison",
            activity_type="EXERCISE",
            is_local=True,
            creator=self.teacher,
            classe=self.classe,
        )
        SessionActivity.objects.create(
            session=self.session,
            activity=self.local,
            is_validated=True,
            validated_by=self.teacher,
            validated_at=timezone.now(),
        )
        self.local.sessions.add(self.session)

    def test_teacher_proposes_own_local_activity(self):
        self.login(self.teacher)
        self.client.post(reverse("propose_activity", args=[self.local.id]))
        proposal = ActivityProposal.objects.get()
        self.assertEqual((proposal.teacher, proposal.status), (self.teacher, "PENDING"))

    def test_same_activity_is_not_proposed_twice(self):
        self.login(self.teacher)
        self.client.post(reverse("propose_activity", args=[self.local.id]))
        self.client.post(reverse("propose_activity", args=[self.local.id]))
        self.assertEqual(ActivityProposal.objects.count(), 1)

    def test_teacher_cannot_propose_someone_elses_activity(self):
        self.login(self.other_teacher)
        self.client.post(reverse("propose_activity", args=[self.local.id]))
        self.assertEqual(ActivityProposal.objects.count(), 0)

    def test_teacher_cannot_accept_a_proposal(self):
        proposal = ActivityProposal.objects.create(activity=self.local, teacher=self.teacher)
        self.login(self.teacher)
        self.client.post(reverse("handle_proposal", args=[proposal.id, "accept"]))
        proposal.refresh_from_db()
        self.assertEqual(proposal.status, "PENDING")

    def test_designer_rejects_a_proposal(self):
        proposal = ActivityProposal.objects.create(activity=self.local, teacher=self.teacher)
        self.login(self.designer)
        self.client.post(reverse("handle_proposal", args=[proposal.id, "reject"]))
        proposal.refresh_from_db()
        self.local.refresh_from_db()
        self.assertEqual(proposal.status, "REJECTED")
        self.assertTrue(self.local.is_local)

    def test_accepting_a_proposal_keeps_the_activity_available_to_its_class(self):
        """Rapport 2.4 : l'acceptation retire l'activité à la classe qui l'a proposée."""
        proposal = ActivityProposal.objects.create(activity=self.local, teacher=self.teacher)
        self.login(self.designer)
        self.client.post(reverse("handle_proposal", args=[proposal.id, "accept"]))

        self.local.refresh_from_db()
        proposal.refresh_from_db()
        self.assertFalse(self.local.is_local)
        self.assertIsNone(self.local.classe)
        self.assertEqual(proposal.status, "ACCEPTED")
        self.assertTrue(
            ActivitySelection.objects.filter(
                classe=self.classe, activity=self.local, is_used=True
            ).exists()
        )
        self.assertTrue(can_student_access_activity(self.student, self.local))

    def test_student_cannot_propose_an_activity(self):
        self.login(self.student)
        response = self.client.post(reverse("propose_activity", args=[self.local.id]))
        self.assertEqual(response.status_code, 403)
        self.assertFalse(ActivityProposal.objects.exists())

    def test_teacher_cannot_open_the_proposals_page(self):
        self.login(self.teacher)
        response = self.client.get(reverse("designer_proposals"))
        self.assertEqual(response.status_code, 403)

    def test_regulator_treats_proposals_through_the_designer_role(self):
        proposal = ActivityProposal.objects.create(activity=self.local, teacher=self.teacher)
        self.login(self.regulator)
        self.client.post(reverse("handle_proposal", args=[proposal.id, "reject"]))
        proposal.refresh_from_db()
        self.assertEqual(proposal.status, "REJECTED")


class ForkViewTests(RevisetechTestCase):
    def test_designer_forks_a_validated_sequence(self):
        original = self.make_sequence(status="VALIDEE")
        self.make_session(original)
        self.login(self.designer)

        response = self.client.post(reverse("create_variant", args=[original.id]))

        variant = original.variants.get()
        self.assertRedirects(response, reverse("manage_sequence", args=[variant.id]))
        self.assertEqual(variant.creator, self.designer)
        self.assertEqual(variant.status, "EN_COURS")

    def test_any_designer_can_fork_a_validated_sequence(self):
        original = self.make_sequence(status="VALIDEE")
        self.login(self.other_designer)

        response = self.client.post(reverse("create_variant", args=[original.id]))

        variant = original.variants.get()
        self.assertRedirects(response, reverse("manage_sequence", args=[variant.id]))
        self.assertEqual(variant.creator, self.other_designer)

    def test_designer_cannot_fork_a_draft(self):
        original = self.make_sequence(status="EN_COURS")
        self.login(self.designer)

        response = self.client.post(reverse("create_variant", args=[original.id]))

        self.assertRedirects(response, reverse("designer_dashboard"))
        self.assertFalse(original.variants.exists())

    def test_validated_sequence_page_offers_the_variant_button(self):
        original = self.make_sequence(status="VALIDEE")
        self.login(self.designer)

        response = self.client.get(reverse("manage_sequence", args=[original.id]))

        self.assertContains(response, reverse("create_variant", args=[original.id]))

    def test_draft_sequence_page_has_no_variant_button(self):
        original = self.make_sequence(status="EN_COURS")
        self.login(self.designer)

        response = self.client.get(reverse("manage_sequence", args=[original.id]))

        self.assertNotContains(response, reverse("create_variant", args=[original.id]))


class DesignerSessionsTests(RevisetechTestCase):
    def test_designer_sessions_lists_only_own_sessions(self):
        mine = self.make_sequence(name="Ma séquence")
        self.make_session(mine, name="Séance visible")
        theirs = self.make_sequence(
            name="Séquence d'autrui",
            creator=self.other_designer,
        )
        self.make_session(theirs, name="Séance d'autrui")

        self.login(self.designer)
        response = self.client.get(reverse("designer_sessions"))

        self.assertContains(response, "Séance visible")
        self.assertNotContains(response, "Séance d'autrui")

    def test_designer_sessions_is_closed_to_teachers(self):
        self.login(self.teacher)
        response = self.client.get(reverse("designer_sessions"))
        self.assertEqual(response.status_code, 403)


class DesignerStatsTests(RevisetechTestCase):
    def test_designer_stats_count_only_own_content(self):
        sequence, session, quiz = self.make_published_quiz(
            questions=2, creator=self.designer
        )
        Result.objects.create(
            student=self.student, activity=quiz, score=1, max_score=2
        )
        other = self.make_sequence(
            name="Séquence d'autrui",
            creator=self.other_designer,
        )
        self.make_session(other)

        self.login(self.designer)
        response = self.client.get(reverse("designer_stats"))

        self.assertEqual(response.context["sequences_count"], 1)
        self.assertEqual(response.context["sessions_count"], 1)
        self.assertEqual(response.context["activities_count"], 1)
        self.assertEqual(response.context["classes_count"], 1)
        self.assertEqual(response.context["results_count"], 1)
        self.assertEqual(response.context["average_score"], 10.0)

    def test_designer_stats_is_closed_to_teachers(self):
        self.login(self.teacher)
        response = self.client.get(reverse("designer_stats"))
        self.assertEqual(response.status_code, 403)


class PromptLibraryTests(RevisetechTestCase):
    def test_the_library_lists_every_prompt(self):
        self.login(self.designer)
        response = self.client.get(reverse("prompt_library"))

        self.assertEqual(response.status_code, 200)
        for item in PROMPTS:
            self.assertContains(response, item["title"])

    def test_the_library_is_closed_to_teachers(self):
        self.login(self.teacher)
        self.assertEqual(self.client.get(reverse("prompt_library")).status_code, 403)

    def test_the_sequence_guide_offers_the_library(self):
        self.login(self.designer)
        response = self.client.get(reverse("construction_guide"))

        self.assertContains(response, f'href="{reverse("prompt_library")}"')

    def test_the_sequence_guide_uses_the_library_prompt(self):
        self.login(self.designer)
        response = self.client.get(reverse("construction_guide"))

        self.assertIn(prompt_text("sequence"), response.content.decode())

    def test_the_session_guide_fills_the_prompt_with_the_session(self):
        sequence = self.make_sequence()
        session = self.make_session(sequence, name="Portes logiques")
        session.objective = ""
        session.save(update_fields=["objective"])

        self.login(self.designer)
        response = self.client.get(
            reverse("session_detail_construction_guide", args=[session.id])
        )
        content = response.content.decode()

        self.assertIn("Prépare le déroulé de la séance « Portes logiques »", content)
        self.assertIn("Objectif : à déduire du support", content)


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