"""Session and activity design fields: import, ordering and removal."""

from django.urls import reverse

from apps.authoring.importing import import_sequence_plan, import_session_detail
from apps.pedagogy.models import (
    Activity,
    ActivityNature,
    SessionActivity,
)
from apps.testing import RevisetechTestCase


class SessionDesignImportTests(RevisetechTestCase):
    def test_sequence_import_keeps_session_movability_flags(self):
        plan = {
            "schema_version": 1,
            "name": "Séquence à flags",
            "planned_sessions": [
                {
                    "name": "Séance fixe",
                    "objective": "Objectif",
                    "is_movable": False,
                    "is_postponable": False,
                },
            ],
        }

        sequence = import_sequence_plan(self.designer, self.chapter, plan)

        session = sequence.sessions.get()
        self.assertFalse(session.is_movable)
        self.assertFalse(session.is_postponable)

    def test_session_detail_import_stores_nature_modalities_and_placement(self):
        sequence = self.make_sequence()
        session = self.make_session(sequence)
        detail = {
            "schema_version": 1,
            "phases": [
                {
                    "name": "Pratique",
                    "instructions": "Faire l'exercice.",
                    "activity": {
                        "type": "QUIZ",
                        "title": "Quiz structuré",
                        "nature": "PRACTICE",
                        "modalities": "Feuille et calculatrice.",
                        "is_movable": False,
                        "is_postponable": False,
                        "is_deletable": False,
                        "questions": [
                            {
                                "text": "Deux et deux ?",
                                "choices": [
                                    {"text": "4", "is_correct": True},
                                    {"text": "5", "is_correct": False},
                                ],
                            }
                        ],
                    },
                }
            ],
        }

        import_session_detail(self.designer, session, detail)

        activity = Activity.objects.get(title="Quiz structuré")
        link = SessionActivity.objects.get(session=session, activity=activity)
        self.assertEqual(activity.nature, ActivityNature.PRACTICE)
        self.assertEqual(activity.modalities, "Feuille et calculatrice.")
        self.assertEqual(link.order, 1)
        self.assertFalse(link.is_movable)
        self.assertFalse(link.is_postponable)
        self.assertFalse(link.is_deletable)


class SessionActivityRemovalTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence()
        self.session = self.make_session(self.sequence)
        self.activity = Activity.objects.create(
            title="Activité de pratique",
            activity_type="QUIZ",
            nature=ActivityNature.PRACTICE,
        )
        self.link = SessionActivity.objects.create(
            session=self.session,
            activity=self.activity,
            order=2,
            is_deletable=True,
        )
        self.login(self.designer)

    def test_designer_can_detach_an_activity_from_the_session(self):
        response = self.client.post(
            reverse(
                "detach_activity_from_session",
                args=[self.session.pk, self.activity.pk],
            )
        )

        self.assertRedirects(
            response,
            reverse(
                "manage_session",
                args=[self.sequence.pk, self.session.pk],
            ),
        )
        self.assertFalse(
            SessionActivity.objects.filter(pk=self.link.pk).exists()
        )
        self.assertTrue(Activity.objects.filter(pk=self.activity.pk).exists())

    def test_a_non_deletable_activity_stays_in_the_session(self):
        self.link.is_deletable = False
        self.link.save(update_fields=["is_deletable"])

        response = self.client.post(
            reverse(
                "detach_activity_from_session",
                args=[self.session.pk, self.activity.pk],
            )
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            SessionActivity.objects.filter(pk=self.link.pk).exists()
        )

    def test_the_session_view_offers_the_remove_action(self):
        response = self.client.get(
            reverse(
                "manage_session",
                args=[self.sequence.pk, self.session.pk],
            )
        )

        self.assertContains(response, "Supprimer")
        self.assertContains(response, "Pratique")
