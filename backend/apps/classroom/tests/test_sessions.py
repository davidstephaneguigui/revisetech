"""Espace enseignant : classes, préparation des séances, suivi des élèves."""


from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.classroom.forms import LocalActivityForm
from apps.classroom.models import (
    ActivitySelection,
    Classe,
    SessionCompletion,
)
from apps.learning.models import (
    Result,
)
from apps.pedagogy.models import Activity, SessionActivity
from apps.testing import RevisetechTestCase


class SessionPreparationTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence, self.session, self.quiz = self.make_published_quiz()
        self.login(self.teacher)

    def test_prepare_page_opens_and_lists_the_activities(self):
        response = self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id])
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["all_activities"], [self.quiz])

    def test_opening_the_preparation_page_stamps_the_session(self):
        self.client.get(reverse("prepare_session", args=[self.classe.id, self.session.id]))
        completion = SessionCompletion.objects.get(classe=self.classe, session=self.session)
        self.assertIsNotNone(completion.prepared_at)

    def test_toggling_a_session_marks_it_done_then_not_done(self):
        url = reverse("toggle_session_completion", args=[self.classe.id, self.session.id])
        self.assertTrue(self.client.post(url).json()["is_completed"])
        self.assertFalse(self.client.post(url).json()["is_completed"])
        self.assertEqual(SessionCompletion.objects.count(), 1)

    def test_toggling_an_activity_hides_it_from_students(self):
        url = reverse("toggle_activity_usage", args=[self.classe.id, self.quiz.id])
        self.assertFalse(self.client.post(url).json()["is_used"])
        self.login(self.student)
        response = self.client.get(reverse("activity_detail", args=[self.quiz.id]))
        self.assertEqual(response.status_code, 404)

    def test_other_teacher_cannot_change_the_preparation(self):
        self.login(self.other_teacher)
        url = reverse("toggle_activity_usage", args=[self.classe.id, self.quiz.id])
        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertTrue(ActivitySelection.objects.get(activity=self.quiz).is_used)

    def test_teacher_creates_a_local_activity_for_the_class(self):
        self.client.post(
            reverse("create_local_activity", args=[self.classe.id, self.session.id]),
            {"title": "Rappel de cours", "activity_type": "COURSE", "content": "…"},
        )
        local = Activity.objects.get(title="Rappel de cours")
        self.assertTrue(local.is_local)
        self.assertEqual((local.classe, local.creator), (self.classe, self.teacher))

    def test_local_activity_is_validated_for_the_session(self):
        self.client.post(
            reverse("create_local_activity", args=[self.classe.id, self.session.id]),
            {"title": "Rappel de cours", "activity_type": "COURSE", "content": "…"},
        )
        local = Activity.objects.get(title="Rappel de cours")
        link = SessionActivity.objects.get(session=self.session, activity=local)
        self.assertTrue(link.is_validated)

    def test_local_activity_form_accepts_audio_video_and_packages(self):
        for filename in (
            "podcast.mp3",
            "capsule.mp4",
            "animation.scorm",
            "exercice.h5p",
        ):
            with self.subTest(filename=filename):
                form = LocalActivityForm(
                    data={
                        "title": "Média",
                        "activity_type": "COURSE",
                        "content": "",
                    },
                    files={
                        "file_upload": SimpleUploadedFile(filename, b"data")
                    },
                )
                self.assertTrue(form.is_valid(), form.errors)

    def test_local_activity_pages_accept_files_and_links(self):
        create = self.client.get(
            reverse("create_local_activity", args=[self.classe.id, self.session.id])
        )
        self.assertContains(create, 'enctype="multipart/form-data"')
        self.assertContains(create, 'name="external_url"')
        self.assertContains(create, 'name="file_upload"')

        self.client.post(
            reverse("create_local_activity", args=[self.classe.id, self.session.id]),
            {"title": "Rappel de cours", "activity_type": "COURSE", "content": "…"},
        )
        local = Activity.objects.get(title="Rappel de cours")
        edit = self.client.get(
            reverse(
                "edit_local_activity",
                args=[self.classe.id, self.session.id, local.id],
            )
        )
        self.assertContains(edit, 'enctype="multipart/form-data"')
        self.assertContains(edit, 'name="external_url"')
        self.assertContains(edit, 'name="file_upload"')

    def test_a_local_quiz_appears_in_the_session_preparation(self):
        self.client.post(
            reverse("create_local_activity", args=[self.classe.id, self.session.id]),
            {
                "title": "Quiz de fin",
                "activity_type": "QUIZ",
                "content": "Consignes",
            },
        )
        quiz = Activity.objects.get(title="Quiz de fin")

        response = self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id])
        )

        self.assertIn(quiz, response.context["all_activities"])
        self.assertContains(response, "Quiz de fin")
        self.assertContains(response, quiz.get_activity_type_display())

    def test_local_activity_can_be_edited_from_preparation(self):
        self.client.post(
            reverse("create_local_activity", args=[self.classe.id, self.session.id]),
            {"title": "Rappel de cours", "activity_type": "COURSE", "content": "Ancien contenu"},
        )
        local = Activity.objects.get(title="Rappel de cours")
        edit_url = reverse(
            "edit_local_activity",
            args=[self.classe.id, self.session.id, local.id],
        )

        prepare = self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id])
        )
        response = self.client.post(
            edit_url,
            {
                "title": "Rappel modifié",
                "activity_type": "EXERCISE",
                "content": "Nouveau contenu",
            },
        )

        local.refresh_from_db()
        self.assertContains(prepare, edit_url)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response["Location"],
            reverse("prepare_session", args=[self.classe.id, self.session.id]),
        )
        self.assertEqual(local.title, "Rappel modifié")
        self.assertEqual(local.activity_type, "EXERCISE")
        self.assertEqual(local.content, "Nouveau contenu")

    def test_global_activity_cannot_be_edited_from_preparation(self):
        edit_url = reverse(
            "edit_local_activity",
            args=[self.classe.id, self.session.id, self.quiz.id],
        )

        prepare = self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id])
        )
        response = self.client.get(edit_url)

        self.assertNotContains(prepare, edit_url)
        self.assertEqual(response.status_code, 404)

    def test_other_teacher_cannot_edit_a_local_activity(self):
        self.client.post(
            reverse("create_local_activity", args=[self.classe.id, self.session.id]),
            {"title": "Rappel de cours", "activity_type": "COURSE", "content": "…"},
        )
        local = Activity.objects.get(title="Rappel de cours")
        self.login(self.other_teacher)

        response = self.client.get(
            reverse(
                "edit_local_activity",
                args=[self.classe.id, self.session.id, local.id],
            )
        )
        self.client.post(
            reverse(
                "edit_local_activity",
                args=[self.classe.id, self.session.id, local.id],
            ),
            {
                "title": "Activité voisine",
                "activity_type": "COURSE",
                "content": "…",
            },
        )

        local.refresh_from_db()
        self.assertEqual(response.status_code, 404)
        self.assertEqual(local.title, "Rappel de cours")

    def test_moving_an_activity_changes_the_order_for_the_class_only(self):
        second = self.make_quiz(self.session, title="Second quiz")
        self.client.post(
            reverse("move_activity", args=[self.classe.id, self.session.id, second.id, "up"])
        )
        response = self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id])
        )
        self.assertEqual(response.context["all_activities"], [second, self.quiz])

    def test_draft_activity_cannot_be_cloned(self):
        """Une activité non validée ne doit pas être copiable."""
        draft = self.make_quiz(self.make_session(self.make_sequence()), title="Non validé")
        self.client.post(
            reverse("add_existing_activity", args=[self.classe.id, self.session.id]),
            {"global_activity_id": draft.id},
        )
        self.assertFalse(Activity.objects.filter(is_local=True, title__startswith="Non validé").exists())

    def test_cloned_quiz_keeps_its_questions(self):
        """Rapport 3.5 : la copie d'un quiz ne reprend pas ses questions."""
        self.client.post(
            reverse("add_existing_activity", args=[self.classe.id, self.session.id]),
            {"global_activity_id": self.quiz.id},
        )
        copy = Activity.objects.get(is_local=True)
        self.assertEqual(copy.cloned_from, self.quiz)
        self.assertEqual(copy.creator, self.teacher)
        self.assertEqual(copy.questions.count(), self.quiz.questions.count())
        self.assertEqual(
            copy.questions.get().choices.count(),
            self.quiz.questions.get().choices.count(),
        )

    def test_add_activity_modal_only_lists_validated_activities(self):
        draft = self.make_quiz(
            self.make_session(self.make_sequence()),
            title="Brouillon",
        )
        response = self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id])
        )
        self.assertIn(self.quiz, response.context["all_global_activities"])
        self.assertNotIn(draft, response.context["all_global_activities"])

    def test_teacher_can_lock_the_sequence_progression_for_a_class(self):
        url = reverse(
            "set_sequence_progression_lock",
            args=[self.classe.id, self.sequence.id],
        )

        self.client.post(url, {"is_locked": "1"})
        self.assertTrue(
            self.classe.locked_sequences.filter(pk=self.sequence.pk).exists()
        )

        self.client.post(url, {})
        self.assertFalse(
            self.classe.locked_sequences.filter(pk=self.sequence.pk).exists()
        )

    def test_teacher_can_lock_a_session_progression_for_a_class(self):
        url = reverse(
            "set_session_progression_lock",
            args=[self.classe.id, self.session.id],
        )

        self.client.post(url, {"is_locked": "1"})
        completion = SessionCompletion.objects.get(
            classe=self.classe,
            session=self.session,
        )
        self.assertTrue(completion.is_locked)

        self.client.post(url, {})
        completion.refresh_from_db()
        self.assertFalse(completion.is_locked)



class NewPreparationTests(RevisetechTestCase):
    def test_the_preparation_page_offers_a_new_preparation(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:preparation"))
        self.assertContains(
            response,
            f'href="{reverse("teacher_preparation_new")}"',
        )

    def test_the_new_preparation_page_lists_only_the_teachers_classes(self):
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        self.login(self.teacher)
        response = self.client.get(reverse("teacher_preparation_new"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.classe.name)
        self.assertNotContains(response, other.name)
        self.assertContains(
            response,
            reverse("class_sequences", args=[self.classe.id]),
        )



class PreparedSessionsTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence, self.session, self.quiz = self.make_published_quiz()

    def test_prepared_sessions_list_only_the_teachers_classes(self):
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        SessionCompletion.objects.create(classe=other, session=self.session)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher_sessions"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.classe.name)
        self.assertContains(response, self.sequence.name)
        self.assertContains(response, self.session.name)
        self.assertContains(
            response,
            reverse("prepare_session", args=[self.classe.id, self.session.id]),
        )
        self.assertNotContains(response, other.name)



class PreparationPageTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.assigned = self.make_sequence(status="VALIDEE", name="Séquence affectée")
        self.session = self.make_session(self.assigned)
        self.classe.sequences.add(self.assigned)

    def test_the_page_lists_the_sequences_assigned_to_the_teacher(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:preparation"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Séquence affectée")
        self.assertNotContains(response, self.classe.name)

    def test_sequences_of_other_teachers_stay_out(self):
        foreign = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        other = self.make_sequence(status="VALIDEE", name="Séquence d'ailleurs")
        foreign.sequences.add(other)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:preparation"))
        self.assertNotContains(response, "Séquence d'ailleurs")
        self.assertNotContains(response, foreign.name)

    def test_an_empty_page_invites_to_choose_a_class(self):
        self.login(self.other_teacher)
        response = self.client.get(reverse("teacher:preparation"))
        self.assertContains(response, "Choisir une classe")

    def test_the_sequences_page_shows_the_work_of_each_class(self):
        self.make_quiz(self.session, title="Quiz de la séquence")
        second = Classe.objects.create(
            name="6ème B", level="6ème", specialty="Générale",
            main_teacher=self.teacher,
        )
        second.students.add(self.outsider)
        second.sequences.add(self.assigned)
        Result.objects.create(
            student=self.student,
            activity=Activity.objects.get(title="Quiz de la séquence"),
            score=1,
            max_score=1,
        )
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:sequences"))
        card = response.context["cards"][0]
        self.assertEqual((card["done_sessions"], card["session_count"]), (0, 1))
        lines = {
            line["classe"].name: (line["worked"], line["total"])
            for line in card["work_lines"]
        }
        self.assertEqual(lines, {"6ème A": (1, 1), "6ème B": (0, 1)})
        self.assertContains(response, "Séances réalisées")
        self.assertContains(response, "1/1")

    def test_the_grid_colours_the_preparation_ratio(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:preparation"))
        tab = response.context["sequence_tabs"][0]
        self.assertEqual((tab["prepared_count"], tab["session_count"]), (0, 1))
        self.assertEqual(tab["prepared_percent"], 0)
        self.assertEqual(tab["readiness_color"], "#dc3545")

        SessionCompletion.objects.create(
            classe=self.classe,
            session=self.session,
            prepared_at=timezone.now(),
        )
        response = self.client.get(reverse("teacher:preparation"))
        tab = response.context["sequence_tabs"][0]
        self.assertEqual(tab["prepared_percent"], 100)
        self.assertEqual(tab["readiness_color"], "#198754")

    def test_the_grid_opens_the_sessions_of_a_sequence(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:preparation"))
        sessions_url = reverse("teacher:preparation_sessions")
        self.assertContains(response, f'{sessions_url}?onglet=sequence-{self.assigned.id}')
        self.assertNotContains(response, "+ Nouvelle préparation")
        tab = response.context["sequence_tabs"][0]
        self.assertEqual((tab["prepared_count"], tab["pending_count"]), (0, 1))

    def test_the_default_tab_lists_the_sessions_to_prepare(self):
        second = self.make_sequence(status="VALIDEE", name="Séquence voisine")
        self.make_session(second)
        self.classe.sequences.add(second)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:preparation_sessions"))
        self.assertEqual(response.context["active_tab"], "a-preparer")
        self.assertEqual(len(response.context["visible_groups"]), 2)
        self.assertContains(
            response,
            reverse("prepare_session", args=[self.classe.id, self.session.id]),
        )

    def test_a_sequence_tab_only_shows_its_own_sessions(self):
        second = self.make_sequence(status="VALIDEE", name="Séquence voisine")
        self.make_session(second, name="Séance voisine")
        self.classe.sequences.add(second)
        self.login(self.teacher)
        response = self.client.get(
            reverse("teacher:preparation_sessions"),
            {"onglet": f"sequence-{self.assigned.id}"},
        )
        groups = response.context["visible_groups"]
        self.assertEqual(response.context["active_tab"], f"sequence-{self.assigned.id}")
        self.assertEqual(len(groups), 1)
        self.assertEqual([row["session"] for row in groups[0]["sessions"]], [self.session])

    def test_the_a_preparer_tab_lists_only_unprepared_sessions(self):
        self.make_session(self.assigned, order=2, name="Séance restante")
        SessionCompletion.objects.create(
            classe=self.classe,
            session=self.session,
            prepared_at=timezone.now(),
        )
        self.login(self.teacher)
        response = self.client.get(
            reverse("teacher:preparation_sessions"),
            {"onglet": "a-preparer"},
        )
        names = [
            row["session"].name
            for group in response.context["visible_groups"]
            for row in group["sessions"]
        ]
        self.assertEqual(names, ["Séance restante"])

    def test_preparing_a_session_takes_it_out_of_a_preparer(self):
        self.login(self.teacher)
        self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id])
        )
        response = self.client.get(
            reverse("teacher:preparation_sessions"),
            {"onglet": "a-preparer"},
        )
        self.assertEqual(response.context["visible_groups"], [])

    def test_an_unknown_tab_falls_back_to_a_preparer(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("teacher:preparation_sessions"),
            {"onglet": "inconnu"},
        )
        self.assertEqual(response.context["active_tab"], "a-preparer")
        self.assertEqual(len(response.context["visible_groups"]), 1)

    def test_the_session_name_opens_the_preparation_from_the_grid(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:preparation_sessions"))
        url = reverse("prepare_session", args=[self.classe.id, self.session.id])
        self.assertContains(response, f"{url}?depuis=preparation")

    def test_the_session_cards_hide_the_classes_and_show_their_state(self):
        second = Classe.objects.create(
            name="2nde C", level="Seconde", specialty="SNT",
            main_teacher=self.teacher,
        )
        second.sequences.add(self.assigned)
        self.login(self.teacher)
        page = reverse("teacher:preparation_sessions")
        tab = {"onglet": f"sequence-{self.assigned.id}"}

        row = self.client.get(page, tab).context["visible_groups"][0]["sessions"][0]
        self.assertEqual((row["prepared_count"], row["class_count"]), (0, 2))
        self.assertFalse(row["ready"])

        self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id])
        )
        row = self.client.get(page, tab).context["visible_groups"][0]["sessions"][0]
        self.assertEqual((row["prepared_count"], row["class_count"]), (1, 2))
        self.assertFalse(row["ready"])
        self.assertContains(self.client.get(page, tab), "En cours")

        self.client.get(
            reverse("prepare_session", args=[second.id, self.session.id])
        )
        response = self.client.get(page, tab)
        self.assertContains(response, "Prête")
        self.assertNotContains(response, self.classe.name)
        self.assertNotContains(response, second.name)

    def test_the_preparation_breadcrumb_replaces_the_class_one(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id]),
            {"depuis": "preparation"},
        )
        labels = [crumb["label"] for crumb in response.context["breadcrumbs"]]
        self.assertEqual(
            labels,
            ["Accueil", "Préparation", self.assigned.name, self.session.name],
        )

    def test_without_origin_the_prepare_page_starts_at_the_classes(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("prepare_session", args=[self.classe.id, self.session.id])
        )
        self.assertEqual(response.context["breadcrumbs"][1]["label"], "Mes Classes")

    def test_reordering_an_activity_keeps_the_preparation_origin(self):
        quiz = self.make_quiz(self.session)
        self.login(self.teacher)
        response = self.client.post(
            reverse("move_activity", args=[self.classe.id, self.session.id, quiz.id, "up"])
            + "?depuis=preparation"
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].endswith("?depuis=preparation"))

