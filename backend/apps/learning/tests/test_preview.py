"""Espace élève : accueil, correction des quiz par l'API, badges."""
import json

from django.urls import reverse

from apps.learning.models import (
    Result,
    StudentSequencePlan,
    StudentSessionPlan,
)
from apps.learning.preview import (
    clear_preview,
    is_catalogue,
    resolve_subject,
    set_catalogue,
    set_preview,
)
from apps.pedagogy.models import Activity, SessionActivity
from apps.testing import RevisetechTestCase

from .helpers import PreviewRequestMixin


class PreviewSubjectTests(PreviewRequestMixin, RevisetechTestCase):
    def test_without_preview_the_subject_is_the_user(self):
        request = self.make_request(self.student)
        self.assertEqual(resolve_subject(request), self.student)

    def test_a_teacher_previews_a_student_of_their_class(self):
        request = self.make_request(self.teacher)
        set_preview(request, self.student)
        self.assertEqual(resolve_subject(request), self.student)

    def test_a_teacher_cannot_preview_a_student_of_another_class(self):
        request = self.make_request(self.other_teacher)
        set_preview(request, self.student)
        self.assertEqual(resolve_subject(request), self.other_teacher)

    def test_clearing_the_preview_gives_the_user_back(self):
        request = self.make_request(self.teacher)
        set_preview(request, self.student)
        clear_preview(request)
        self.assertEqual(resolve_subject(request), self.teacher)



class CataloguePreviewTests(PreviewRequestMixin, RevisetechTestCase):
    def test_a_privileged_account_without_a_class_can_open_the_catalogue(self):
        request = self.make_request(self.regulator)
        set_catalogue(request)
        self.assertTrue(is_catalogue(request))

    def test_an_account_that_manages_a_class_cannot_open_the_catalogue(self):
        request = self.make_request(self.teacher)
        set_catalogue(request)
        self.assertFalse(is_catalogue(request))

    def test_a_student_without_a_class_cannot_open_the_catalogue(self):
        request = self.make_request(self.outsider)
        set_catalogue(request)
        self.assertFalse(is_catalogue(request))

    def test_the_catalogue_closes_when_the_account_gets_a_class(self):
        request = self.make_request(self.regulator)
        set_catalogue(request)
        self.classe.main_teacher = self.regulator
        self.classe.save()
        self.assertFalse(is_catalogue(request))

    def test_previewing_a_student_leaves_the_catalogue(self):
        request = self.make_request(self.regulator)
        set_catalogue(request)
        set_preview(request, self.student)
        self.assertFalse(is_catalogue(request))

    def test_clearing_the_preview_leaves_the_catalogue(self):
        request = self.make_request(self.regulator)
        set_catalogue(request)
        clear_preview(request)
        self.assertFalse(is_catalogue(request))



class CatalogueViewTests(RevisetechTestCase):
    def open_catalogue(self, user=None):
        self.login(user or self.regulator)
        return self.client.post(reverse("preview_catalogue"))

    def test_a_privileged_account_without_a_class_opens_the_arena(self):
        response = self.open_catalogue()
        self.assertRedirects(response, reverse("student_home"))
        response = self.client.get(reverse("student_home"))
        self.assertTemplateUsed(response, "learning/arena.html")
        self.assertEqual(response.context["student_data"]["username"], "catalogue")

    def test_a_teacher_cannot_activate_the_catalogue(self):
        self.login(self.teacher)
        response = self.client.post(reverse("preview_catalogue"))
        self.assertEqual(response.status_code, 403)

    def test_the_catalogue_lists_every_validated_sequence(self):
        self.make_published_quiz()
        self.make_sequence(status="VALIDEE", name="Séquence non assignée")
        self.make_sequence(status="EN_COURS", name="Brouillon")
        self.open_catalogue()
        response = self.client.get(reverse("api_student_sequences"))
        names = {row["name"] for row in response.json()}
        self.assertIn("Séquence non assignée", names)
        self.assertNotIn("Brouillon", names)

    def test_the_catalogue_hides_local_activities(self):
        seq, session, quiz = self.make_published_quiz()
        local = Activity.objects.create(
            title="Exercice local",
            activity_type="QUIZ",
            is_local=True,
            classe=self.classe,
        )
        local.sessions.add(session)
        SessionActivity.objects.filter(session=session, activity=local).update(
            is_validated=True
        )
        self.open_catalogue()
        response = self.client.get(
            reverse("api_student_sequence_activities", args=[seq.id])
        )
        titles = {row["title"] for row in response.json()}
        self.assertIn(quiz.title, titles)
        self.assertNotIn("Exercice local", titles)



    def test_the_catalogue_progression_is_empty(self):
        self.make_published_quiz()
        self.open_catalogue()
        response = self.client.get(reverse("api_student_score"))
        data = response.json()
        self.assertEqual(data["quizzes_done"], 0)
        self.assertFalse(data["has_results"])
        self.assertEqual(data["percent"], 0)
        self.assertEqual(data["band"]["label"], "À découvrir")
        self.assertEqual(data["completed_sequences"], 0)
        self.assertEqual(data["total_sequences"], 1)
        self.assertEqual(data["badges"], [])

    def test_the_catalogue_opens_a_validated_quiz(self):
        _, _, quiz = self.make_published_quiz()
        self.open_catalogue()
        response = self.client.get(reverse("api_get_quiz", args=[quiz.id]))
        self.assertEqual(response.status_code, 200)

    def test_the_catalogue_refuses_a_quiz_outside_the_reference(self):
        seq = self.make_sequence(status="EN_COURS")
        session = self.make_session(seq, is_validated=True)
        quiz = self.make_quiz(session, title="Brouillon")
        SessionActivity.objects.filter(session=session, activity=quiz).update(
            is_validated=True
        )
        self.open_catalogue()
        response = self.client.get(reverse("api_get_quiz", args=[quiz.id]))
        self.assertEqual(response.status_code, 403)

    def test_the_catalogue_cannot_submit_a_quiz(self):
        _, _, quiz = self.make_published_quiz()
        self.open_catalogue()
        response = self.client.post(
            reverse("api_submit_quiz", args=[quiz.id]),
            data=json.dumps({"answers": {}}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Result.objects.exists())



class PreviewViewTests(RevisetechTestCase):
    def test_a_teacher_gets_the_picker_instead_of_a_redirect(self):
        self.login(self.teacher)
        response = self.client.get(reverse("student_home"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "learning/preview_picker.html")
        self.assertEqual(list(response.context["classes"]), [self.classe])

    def test_a_teacher_previews_a_student_and_sees_the_arena(self):
        self.login(self.teacher)
        response = self.client.post(
            reverse("preview_start", args=[self.student.id]), follow=True
        )
        self.assertTemplateUsed(response, "learning/arena.html")
        self.assertEqual(
            response.context["student_data"]["username"], self.student.username
        )

    def test_a_teacher_cannot_preview_a_student_of_another_class(self):
        self.login(self.other_teacher)
        response = self.client.post(reverse("preview_start", args=[self.student.id]))
        self.assertEqual(response.status_code, 404)
        self.assertNotIn("preview_student", self.client.session)

    def test_leaving_the_preview_returns_to_the_picker(self):
        self.login(self.teacher)
        self.client.post(reverse("preview_start", args=[self.student.id]))
        self.client.post(reverse("preview_stop"))
        response = self.client.get(reverse("student_home"))
        self.assertTemplateUsed(response, "learning/preview_picker.html")

    def test_a_preview_reads_the_sequences_of_the_previewed_student(self):
        self.make_published_quiz()
        self.login(self.teacher)
        self.client.post(reverse("preview_start", args=[self.student.id]))
        response = self.client.get(reverse("api_student_sequences"))
        self.assertEqual(len(response.json()), 1)

    def test_a_preview_cannot_submit_a_quiz(self):
        _, _, quiz = self.make_published_quiz()
        self.login(self.teacher)
        self.client.post(reverse("preview_start", args=[self.student.id]))
        response = self.client.post(
            reverse("api_submit_quiz", args=[quiz.id]),
            data=json.dumps({"answers": {}}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Result.objects.filter(student=self.student).exists())

    def test_a_preview_cannot_reorder_the_programme(self):
        sequence, _, _ = self.make_published_quiz()
        self.login(self.teacher)
        self.client.post(reverse("preview_start", args=[self.student.id]))
        response = self.client.post(
            reverse("api_reorder_progression"),
            data=json.dumps({"sequences": [sequence.id]}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(StudentSequencePlan.objects.exists())

    def test_a_preview_cannot_postpone_a_sequence(self):
        sequence, _, _ = self.make_published_quiz()
        self.login(self.teacher)
        self.client.post(reverse("preview_start", args=[self.student.id]))
        response = self.client.post(
            reverse("api_postpone_sequence", args=[sequence.id]),
            data=json.dumps({"postponed": True}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(StudentSequencePlan.objects.exists())

    def test_a_preview_cannot_touch_the_session_order(self):
        sequence, session, _ = self.make_published_quiz()
        self.login(self.teacher)
        self.client.post(reverse("preview_start", args=[self.student.id]))
        reorder = self.client.post(
            reverse("api_reorder_sequence_sessions", args=[sequence.id]),
            data=json.dumps({"sessions": [session.id]}),
            content_type="application/json",
        )
        postpone = self.client.post(
            reverse("api_postpone_session", args=[session.id]),
            data=json.dumps({"postponed": True}),
            content_type="application/json",
        )
        self.assertEqual(reorder.status_code, 403)
        self.assertEqual(postpone.status_code, 403)
        self.assertFalse(StudentSessionPlan.objects.exists())

