"""Matrice des transitions du cycle de vie d'une séquence."""
from datetime import timedelta

from django.utils import timezone

from apps.regulation import workflow
from apps.testing import RevisetechTestCase

TRANSITIONS_ATTENDUES = {
    ("submit_content", "EN_COURS", "SOUMISE"),
    ("cancel_submission", "SOUMISE", "EN_COURS"),
    ("request_second_review", "SOUMISE", "SOUMISE"),
    ("validate_content", "SOUMISE", "VALIDEE"),
    ("reject_content", "SOUMISE", "ARCHIVEE"),
    ("invalidate_content", "VALIDEE", "EN_COURS"),
    ("abandon", "VALIDEE", "ARCHIVEE"),
    ("auto_archive", "SOUMISE", "ARCHIVEE"),
}


class TransitionMatrixTests(RevisetechTestCase):
    def test_la_table_declare_exactement_ces_transitions(self):
        reelles = {
            (action, depart, arrivee)
            for action, (departs, arrivee, _role) in workflow.TRANSITIONS.items()
            for depart in departs
        }
        self.assertEqual(reelles, TRANSITIONS_ATTENDUES)


class TimestampTests(RevisetechTestCase):
    def test_submission_stamps_the_sequence(self):
        sequence = self.make_sequence(status="EN_COURS")
        self.make_quiz(self.make_session(sequence))
        workflow.apply(sequence, "submit_content", self.designer)
        sequence.refresh_from_db()
        self.assertIsNotNone(sequence.submitted_at)

    def test_validation_stamps_the_sequence(self):
        sequence = self.make_sequence(status="SOUMISE")
        workflow.apply(sequence, "validate_content", self.regulator)
        sequence.refresh_from_db()
        self.assertIsNotNone(sequence.validated_at)
        self.assertIsNone(sequence.submitted_at)

    def test_validation_clears_unreviewed_changes(self):
        sequence = self.make_sequence(
            status="SOUMISE",
            has_unreviewed_changes=True,
        )
        workflow.apply(sequence, "validate_content", self.regulator)
        sequence.refresh_from_db()
        self.assertFalse(sequence.has_unreviewed_changes)

    def test_invalidation_clears_the_validation_date(self):
        sequence = self.make_sequence(status="VALIDEE", validated_at=timezone.now())
        workflow.apply(sequence, "invalidate_content", self.regulator)
        sequence.refresh_from_db()
        self.assertIsNone(sequence.validated_at)

    def test_second_review_keeps_the_submission_date(self):
        submitted = timezone.now() - timedelta(days=1)
        sequence = self.make_sequence(status="SOUMISE", submitted_at=submitted)
        workflow.apply(sequence, "request_second_review", self.regulator)
        sequence.refresh_from_db()
        self.assertEqual(sequence.submitted_at, submitted)    