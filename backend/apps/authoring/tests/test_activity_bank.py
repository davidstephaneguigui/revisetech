"""Designer workshop: sequences, sessions, quizzes, activity proposals."""


from django.urls import reverse

from apps.authoring.models import ActivityProposal
from apps.pedagogy.models import Activity, SessionActivity
from apps.pedagogy.services import clone_activity
from apps.testing import RevisetechTestCase


class ActivityBankTests(RevisetechTestCase):
    def test_designer_bank_lists_validated_and_accepted_activities_without_class_form(self):
        _, _, quiz = self.make_published_quiz()
        accepted = Activity.objects.create(
            title="Activité acceptée",
            activity_type="COURSE",
        )
        ActivityProposal.objects.create(
            activity=accepted,
            teacher=self.teacher,
            status="ACCEPTED",
        )
        self.login(self.designer)

        response = self.client.get(reverse("activity_bank"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["bank_mode"], "designer")
        self.assertEqual(
            [crumb["label"] for crumb in response.context["breadcrumbs"]],
            ["Accueil", "Banque des activités"],
        )
        self.assertContains(response, quiz.title)
        self.assertContains(response, accepted.title)
        self.assertContains(response, "row-cols-lg-4")
        self.assertNotContains(response, "row-cols-lg-6")
        self.assertNotContains(response, 'name="class_id"')

    def test_challenges_live_in_the_purple_tab_and_not_in_type_tabs(self):
        challenge = Activity.objects.create(
            title="Défi binaire",
            activity_type="EXERCISE",
            is_challenge=True,
            difficulty=1,
        )
        ActivityProposal.objects.create(
            activity=challenge,
            teacher=self.teacher,
            status="ACCEPTED",
        )
        self.login(self.designer)

        response = self.client.get(reverse("activity_bank"))

        tabs = {tab["key"]: tab["activities"] for tab in response.context["tabs"]}
        self.assertIn(challenge, tabs["defis"])
        self.assertNotIn(challenge, tabs["exercices"])
        self.assertContains(response, "bank-tab--defis")
        self.assertContains(response, "Défi binaire")

    def test_whiteboards_have_their_bank_tab(self):
        board = Activity.objects.create(
            title="Tableau de test",
            activity_type="WHITEBOARD",
        )
        ActivityProposal.objects.create(
            activity=board,
            teacher=self.teacher,
            status="ACCEPTED",
        )
        self.login(self.designer)

        response = self.client.get(reverse("activity_bank"))

        tabs = {
            tab["key"]: tab["activities"]
            for tab in response.context["tabs"]
        }
        self.assertIn(board, tabs["tableaux"])
        self.assertContains(response, "Tableaux blancs")

    def test_reuse_count_counts_direct_clones(self):
        _, _, quiz = self.make_published_quiz()
        clone_activity(quiz, creator=self.other_designer)
        first_clone = clone_activity(quiz, creator=self.teacher)
        clone_activity(first_clone, creator=self.teacher)
        self.login(self.designer)

        response = self.client.get(reverse("activity_bank"))

        listed = next(
            item
            for item in response.context["tabs"][0]["activities"]
            if item.pk == quiz.pk
        )
        self.assertEqual(listed.reuse_count, 2)
        self.assertContains(response, "2 réutilisations")

    def test_a_card_click_leads_to_the_activity_detail(self):
        activity = Activity.objects.create(
            title="Activité détaillée",
            activity_type="COURSE",
            objective="Comprendre le binaire.",
            content="Description complète.",
            external_url="https://example.com/binaire",
        )
        ActivityProposal.objects.create(
            activity=activity,
            teacher=self.teacher,
            status="ACCEPTED",
        )
        self.login(self.designer)

        bank = self.client.get(reverse("activity_bank"))
        detail = self.client.get(reverse("activity_detail", args=[activity.id]))

        self.assertContains(bank, "stretched-link")
        self.assertContains(bank, reverse("activity_detail", args=[activity.id]))
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "Comprendre le binaire.")
        self.assertContains(detail, "Description complète.")
        self.assertContains(detail, "https://example.com/binaire")

    def test_the_use_button_opens_a_modal_with_details_and_class_form(self):
        activity = Activity.objects.create(
            title="Activité modale",
            activity_type="COURSE",
            objective="Objectif de la modale.",
            content="Description de la modale.",
        )
        ActivityProposal.objects.create(
            activity=activity,
            teacher=self.teacher,
            status="ACCEPTED",
        )
        self.login(self.teacher)

        response = self.client.get(reverse("teacher:activity_bank"))

        self.assertContains(
            response,
            f'data-bs-target="#activity-action-{activity.id}"',
        )
        self.assertContains(response, f'id="activity-action-{activity.id}"')
        self.assertContains(
            response,
            f'form="activity-use-form-{activity.id}"',
        )
        self.assertContains(response, "Objectif de la modale.")
        self.assertContains(response, "Description de la modale.")

    def test_teacher_bank_uses_the_same_grid_with_class_form(self):
        _, _, quiz = self.make_published_quiz()
        self.login(self.teacher)

        response = self.client.get(reverse("teacher:activity_bank"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["bank_mode"], "teacher")
        self.assertContains(response, quiz.title)
        self.assertContains(response, "row-cols-lg-4")
        self.assertContains(response, 'name="class_id"')

    def test_teacher_cannot_open_the_designer_bank(self):
        self.login(self.teacher)

        response = self.client.get(reverse("activity_bank"))

        self.assertEqual(response.status_code, 403)



class BankCloneTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.source_sequence, self.source_session, self.source_quiz = (
            self.make_published_quiz()
        )
        self.target_sequence = self.make_sequence(name="Ma séquence cible")
        self.target_session = self.make_session(
            self.target_sequence, name="Séance cible"
        )
        self.login(self.designer)

    def test_the_designer_bank_offers_a_clone_form(self):
        response = self.client.get(reverse("activity_bank"))

        self.assertContains(
            response,
            reverse("clone_bank_activity", args=[self.source_quiz.id]),
        )
        self.assertContains(response, 'name="session_id"')
        self.assertContains(response, self.target_session.name)

    def test_cloning_creates_an_owned_copy_and_opens_it_for_editing(self):
        response = self.client.post(
            reverse("clone_bank_activity", args=[self.source_quiz.id]),
            {},
        )
        clone = Activity.objects.get(cloned_from=self.source_quiz)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response["Location"],
            reverse("edit_activity", args=[clone.id]),
        )
        self.assertEqual(clone.creator, self.designer)
        self.assertFalse(clone.is_local)
        self.assertEqual(clone.title, f"{self.source_quiz.title} (Copie)")
        self.assertEqual(
            clone.questions.count(),
            self.source_quiz.questions.count(),
        )
        self.assertFalse(clone.sessions.exists())

        edit = self.client.get(reverse("edit_activity", args=[clone.id]))
        questions = self.client.get(
            reverse("manage_quiz_questions", args=[clone.id])
        )
        self.assertEqual(edit.status_code, 200)
        self.assertContains(edit, "Rattacher à une séance")
        self.assertEqual(questions.status_code, 200)

    def test_cloning_into_a_session_attaches_and_flags_the_sequence(self):
        response = self.client.post(
            reverse("clone_bank_activity", args=[self.source_quiz.id]),
            {"session_id": self.target_session.id},
        )
        clone = Activity.objects.get(cloned_from=self.source_quiz)

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            SessionActivity.objects.filter(
                session=self.target_session,
                activity=clone,
            ).exists()
        )
        self.target_sequence.refresh_from_db()
        self.assertTrue(self.target_sequence.has_unreviewed_changes)

    def test_a_detached_clone_can_be_attached_later(self):
        self.client.post(
            reverse("clone_bank_activity", args=[self.source_quiz.id]),
            {},
        )
        clone = Activity.objects.get(cloned_from=self.source_quiz)

        response = self.client.post(
            reverse("attach_activity_to_session", args=[clone.id]),
            {"session_id": self.target_session.id},
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            SessionActivity.objects.filter(
                session=self.target_session,
                activity=clone,
            ).exists()
        )
        self.target_sequence.refresh_from_db()
        self.assertTrue(self.target_sequence.has_unreviewed_changes)

    def test_the_owner_can_turn_the_clone_into_an_exercise_or_challenge(self):
        self.client.post(
            reverse("clone_bank_activity", args=[self.source_quiz.id]),
            {},
        )
        clone = Activity.objects.get(cloned_from=self.source_quiz)

        response = self.client.post(
            reverse("edit_activity", args=[clone.id]),
            {
                "title": clone.title,
                "activity_type": "EXERCISE",
                "is_challenge": "on",
                "difficulty": "2",
                "objective": "Mobiliser la séquence.",
                "content": "Consignes.",
                "external_url": "",
            },
        )

        clone.refresh_from_db()
        self.source_quiz.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(clone.activity_type, "EXERCISE")
        self.assertTrue(clone.is_challenge)
        self.assertEqual(clone.difficulty, 2)
        self.assertEqual(self.source_quiz.activity_type, "QUIZ")
        self.assertFalse(self.source_quiz.is_challenge)

    def test_the_owner_can_add_questions_to_a_detached_clone(self):
        self.client.post(
            reverse("clone_bank_activity", args=[self.source_quiz.id]),
            {},
        )
        clone = Activity.objects.get(cloned_from=self.source_quiz)

        response = self.client.post(
            reverse("manage_quiz_questions", args=[clone.id]),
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
        self.assertEqual(clone.questions.count(), 2)

    def test_another_designer_cannot_edit_or_attach_the_clone(self):
        self.client.post(
            reverse("clone_bank_activity", args=[self.source_quiz.id]),
            {},
        )
        clone = Activity.objects.get(cloned_from=self.source_quiz)
        self.login(self.other_designer)

        edit = self.client.get(reverse("edit_activity", args=[clone.id]))
        attach = self.client.post(
            reverse("attach_activity_to_session", args=[clone.id]),
            {"session_id": self.target_session.id},
        )

        self.assertEqual(edit.status_code, 404)
        self.assertEqual(attach.status_code, 404)

    def test_a_draft_activity_cannot_be_cloned_from_the_bank(self):
        draft = self.make_quiz(
            self.make_session(self.make_sequence()),
            title="Brouillon",
        )

        response = self.client.post(
            reverse("clone_bank_activity", args=[draft.id]),
            {},
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(Activity.objects.filter(cloned_from=draft).exists())



class ClonedActivitiesAccordionTests(RevisetechTestCase):
    def make_source(self):
        source = Activity.objects.create(
            title="Source partagée",
            activity_type="COURSE",
        )
        ActivityProposal.objects.create(
            activity=source,
            teacher=self.teacher,
            status="ACCEPTED",
        )
        return source

    def test_the_designer_sees_only_own_clones_in_a_collapsed_accordion(self):
        source = self.make_source()
        mine = clone_activity(source, creator=self.designer)
        theirs = clone_activity(source, creator=self.other_designer)
        self.login(self.designer)

        response = self.client.get(reverse("activity_bank"))

        self.assertEqual(response.context["clones_count"], 1)
        self.assertEqual(list(response.context["clones"]), [mine])
        self.assertContains(response, "Activités clonées et modifiées")
        self.assertContains(response, "accordion-button collapsed")
        self.assertContains(response, 'data-bs-target="#clonedActivities"')
        self.assertContains(response, reverse("edit_activity", args=[mine.id]))
        self.assertNotContains(response, reverse("edit_activity", args=[theirs.id]))

    def test_show_more_button_only_appears_beyond_two_rows(self):
        source = self.make_source()
        clones = [
            clone_activity(source, creator=self.designer)
            for _ in range(12)
        ]
        self.login(self.designer)

        response = self.client.get(reverse("activity_bank"))

        self.assertEqual(len(response.context["clones"]), 12)
        self.assertEqual(list(response.context["more_clones"]), [])
        self.assertNotContains(response, "En voir plus…")

        extra = clone_activity(source, creator=self.designer)
        response = self.client.get(reverse("activity_bank"))

        self.assertEqual(len(response.context["clones"]), 12)
        self.assertIn(extra, response.context["clones"])
        self.assertEqual(list(response.context["more_clones"]), [clones[0]])
        self.assertContains(response, "En voir plus…")
        self.assertContains(
            response,
            reverse("edit_activity", args=[extra.id]),
        )

    def test_the_teacher_bank_has_no_personal_clone_accordion(self):
        source = self.make_source()
        clone_activity(source, creator=self.designer)
        self.login(self.teacher)

        response = self.client.get(reverse("teacher:activity_bank"))

        self.assertNotIn("clones_count", response.context)
        self.assertNotContains(response, "Activités clonées et modifiées")

