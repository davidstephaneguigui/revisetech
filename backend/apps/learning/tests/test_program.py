"""Espace élève : accueil, correction des quiz par l'API, badges."""
import json

from django.urls import reverse

from apps.classroom.models import (
    SessionCompletion,
)
from apps.testing import RevisetechTestCase


class StudentProgramTests(RevisetechTestCase):
    def publish(self, name, chapter=None):
        sequence = self.make_sequence(
            status="VALIDEE", name=name, chapter=chapter or self.chapter
        )
        self.classe.sequences.add(sequence)
        return sequence

    def reorder(self, sequence_ids):
        return self.client.post(
            reverse("api_reorder_progression"),
            data=json.dumps({"sequences": sequence_ids}),
            content_type="application/json",
        )

    def postpone(self, sequence, postponed=True):
        return self.client.post(
            reverse("api_postpone_sequence", args=[sequence.id]),
            data=json.dumps({"postponed": postponed}),
            content_type="application/json",
        )

    def program(self):
        return self.client.get(reverse("api_student_progression")).json()

    def test_the_programme_is_listed_in_the_default_order(self):
        self.publish("Beta")
        self.publish("Alpha")
        self.login(self.student)

        payload = self.program()

        self.assertEqual([item["name"] for item in payload], ["Alpha", "Beta"])
        self.assertEqual([item["position"] for item in payload], [0, 0])
        self.assertFalse(any(item["is_postponed"] for item in payload))

    def test_reordering_stores_the_student_order(self):
        alpha = self.publish("Alpha")
        beta = self.publish("Beta")
        self.login(self.student)

        response = self.reorder([beta.id, alpha.id])
        payload = self.program()

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["name"] for item in payload], ["Beta", "Alpha"])
        self.assertEqual([item["position"] for item in payload], [1, 2])

    def test_an_incomplete_order_is_refused(self):
        alpha = self.publish("Alpha")
        self.publish("Beta")
        self.login(self.student)

        response = self.reorder([alpha.id])

        self.assertEqual(response.status_code, 400)

    def test_a_postponed_sequence_goes_to_the_waiting_list(self):
        self.publish("Alpha")
        beta = self.publish("Beta")
        self.publish("Gamma")
        self.login(self.student)

        self.postpone(beta)
        payload = self.program()

        self.assertEqual(
            [item["name"] for item in payload], ["Alpha", "Gamma", "Beta"]
        )
        self.assertTrue(payload[-1]["is_postponed"])

    def test_bringing_a_sequence_back_puts_it_last(self):
        alpha = self.publish("Alpha")
        self.publish("Beta")
        self.login(self.student)

        self.postpone(alpha)
        self.postpone(alpha, postponed=False)
        payload = self.program()

        self.assertEqual([item["name"] for item in payload], ["Beta", "Alpha"])
        self.assertFalse(any(item["is_postponed"] for item in payload))

    def test_the_order_belongs_to_the_student(self):
        alpha = self.publish("Alpha")
        beta = self.publish("Beta")
        self.classe.students.add(self.outsider)
        self.login(self.student)
        self.reorder([beta.id, alpha.id])

        self.login(self.outsider)
        payload = self.program()

        self.assertEqual([item["name"] for item in payload], ["Alpha", "Beta"])

    def test_a_sequence_outside_the_class_cannot_be_postponed(self):
        sequence = self.make_sequence(status="VALIDEE", name="Hors classe")
        self.login(self.student)

        response = self.postpone(sequence)

        self.assertEqual(response.status_code, 404)

    def test_the_notebook_follows_the_student_order(self):
        alpha = self.publish("Alpha")
        beta = self.publish("Beta")
        self.login(self.student)
        self.reorder([beta.id, alpha.id])

        payload = self.client.get(reverse("api_student_sequences")).json()

        self.assertEqual([item["name"] for item in payload], ["Beta", "Alpha"])

    def test_a_postponed_sequence_leaves_the_notebook(self):
        alpha = self.publish("Alpha")
        self.publish("Beta")
        self.login(self.student)
        self.postpone(alpha)

        payload = self.client.get(reverse("api_student_sequences")).json()

        self.assertEqual([item["name"] for item in payload], ["Beta"])

    def test_a_locked_sequence_cannot_be_reordered_or_postponed(self):
        alpha = self.publish("Alpha")
        beta = self.publish("Beta")
        self.classe.locked_sequences.add(alpha)
        self.login(self.student)

        moved = self.reorder([beta.id, alpha.id])
        postponed = self.postpone(alpha)
        payload = {item["name"]: item for item in self.program()}

        self.assertEqual(moved.status_code, 403)
        self.assertEqual(postponed.status_code, 403)
        self.assertTrue(payload["Alpha"]["is_locked"])
        self.assertFalse(payload["Beta"]["is_locked"])

    def test_the_programme_default_order_uses_the_regulator_rank(self):
        alpha = self.publish("Alpha")
        beta = self.publish("Beta")
        alpha.program_rank = 2
        alpha.save(update_fields=["program_rank"])
        beta.program_rank = 1
        beta.save(update_fields=["program_rank"])
        self.login(self.student)

        payload = self.program()

        self.assertEqual(
            [item["name"] for item in payload],
            ["Beta", "Alpha"],
        )



class StudentSessionPlanTests(RevisetechTestCase):
    def publish(self, name, session_names=("Séance 1", "Séance 2")):
        sequence = self.make_sequence(status="VALIDEE", name=name)
        self.classe.sequences.add(sequence)
        sessions = []
        for order, session_name in enumerate(session_names, start=1):
            session = self.make_session(
                sequence, order=order, name=session_name, is_validated=True
            )
            SessionCompletion.objects.get_or_create(
                classe=self.classe, session=session, defaults={"is_included": True}
            )
            sessions.append(session)
        return sequence, sessions

    def sessions(self, sequence):
        return self.client.get(
            reverse("api_student_sequence_sessions", args=[sequence.id])
        ).json()

    def reorder(self, sequence, session_ids):
        return self.client.post(
            reverse("api_reorder_sequence_sessions", args=[sequence.id]),
            data=json.dumps({"sessions": session_ids}),
            content_type="application/json",
        )

    def postpone(self, session, postponed=True):
        return self.client.post(
            reverse("api_postpone_session", args=[session.id]),
            data=json.dumps({"postponed": postponed}),
            content_type="application/json",
        )

    def test_the_sessions_follow_the_designer_order_by_default(self):
        sequence, _ = self.publish("Séquence")
        self.login(self.student)

        payload = self.sessions(sequence)

        self.assertEqual(
            [item["name"] for item in payload], ["Séance 1", "Séance 2"]
        )
        self.assertEqual([item["position"] for item in payload], [0, 0])
        self.assertFalse(any(item["is_postponed"] for item in payload))

    def test_reordering_stores_the_student_order(self):
        sequence, (first, second) = self.publish("Séquence")
        self.login(self.student)

        response = self.reorder(sequence, [second.id, first.id])
        payload = self.sessions(sequence)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["name"] for item in payload], ["Séance 2", "Séance 1"]
        )
        self.assertEqual([item["position"] for item in payload], [1, 2])

    def test_an_incomplete_order_is_refused(self):
        sequence, (first, _) = self.publish("Séquence")
        self.login(self.student)

        response = self.reorder(sequence, [first.id])

        self.assertEqual(response.status_code, 400)

    def test_a_postponed_session_goes_to_the_waiting_list(self):
        sequence, (first, _) = self.publish("Séquence")
        self.login(self.student)

        self.postpone(first)
        payload = self.sessions(sequence)

        self.assertEqual(
            [item["name"] for item in payload], ["Séance 2", "Séance 1"]
        )
        self.assertTrue(payload[-1]["is_postponed"])

    def test_bringing_a_session_back_puts_it_last(self):
        sequence, (first, _) = self.publish("Séquence")
        self.login(self.student)

        self.postpone(first)
        self.postpone(first, postponed=False)
        payload = self.sessions(sequence)

        self.assertEqual(
            [item["name"] for item in payload], ["Séance 2", "Séance 1"]
        )
        self.assertFalse(any(item["is_postponed"] for item in payload))

    def test_the_session_order_belongs_to_the_student(self):
        sequence, (first, second) = self.publish("Séquence")
        self.classe.students.add(self.outsider)
        self.login(self.student)
        self.reorder(sequence, [second.id, first.id])

        self.login(self.outsider)
        payload = self.sessions(sequence)

        self.assertEqual(
            [item["name"] for item in payload], ["Séance 1", "Séance 2"]
        )

    def test_a_session_of_another_class_cannot_be_postponed(self):
        sequence = self.make_sequence(status="VALIDEE", name="Hors classe")
        session = self.make_session(sequence, name="Séance cachée")
        self.login(self.student)

        response = self.postpone(session)

        self.assertEqual(response.status_code, 404)

    def test_a_session_excluded_from_the_class_is_not_listed(self):
        sequence, (_, second) = self.publish("Séquence")
        SessionCompletion.objects.filter(
            classe=self.classe, session=second
        ).update(is_included=False)
        self.login(self.student)

        payload = self.sessions(sequence)

        self.assertEqual([item["name"] for item in payload], ["Séance 1"])

    def test_a_non_movable_session_keeps_its_position(self):
        sequence, (first, second) = self.publish("Séquence")
        first.is_movable = False
        first.save(update_fields=["is_movable"])
        self.login(self.student)

        response = self.reorder(sequence, [second.id, first.id])
        payload = self.sessions(sequence)

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            [item["name"] for item in payload], ["Séance 1", "Séance 2"]
        )
        self.assertFalse(payload[0]["is_movable"])

    def test_a_non_postponable_session_cannot_be_postponed(self):
        sequence, (first, _) = self.publish("Séquence")
        first.is_postponable = False
        first.save(update_fields=["is_postponable"])
        self.login(self.student)

        response = self.postpone(first)
        payload = self.sessions(sequence)

        self.assertEqual(response.status_code, 403)
        self.assertFalse(any(item["is_postponed"] for item in payload))
        self.assertFalse(payload[0]["is_postponable"])

    def test_a_teacher_locked_session_cannot_be_moved_or_postponed(self):
        sequence, (first, second) = self.publish("Séquence")
        SessionCompletion.objects.filter(
            classe=self.classe, session=first
        ).update(is_locked=True)
        self.login(self.student)

        moved = self.reorder(sequence, [second.id, first.id])
        postponed = self.postpone(first)
        payload = self.sessions(sequence)

        self.assertEqual(moved.status_code, 403)
        self.assertEqual(postponed.status_code, 403)
        self.assertTrue(payload[0]["is_locked"])

    def test_a_locked_sequence_locks_its_sessions(self):
        sequence, (first, second) = self.publish("Séquence")
        self.classe.locked_sequences.add(sequence)
        self.login(self.student)

        moved = self.reorder(sequence, [second.id, first.id])
        postponed = self.postpone(first)
        payload = self.sessions(sequence)

        self.assertEqual(moved.status_code, 403)
        self.assertEqual(postponed.status_code, 403)
        self.assertTrue(all(item["is_locked"] for item in payload))

