"""Transition matrix of a sequence lifecycle."""
from datetime import timedelta

from django.utils import timezone

from apps.pedagogy.models import SessionActivity
from apps.regulation import workflow
from apps.testing import RevisetechTestCase

TRANSITIONS_ATTENDUES = {
    ("submit_content", "DRAFT", "SUBMITTED"),
    ("cancel_submission", "SUBMITTED", "DRAFT"),
    ("request_second_review", "SUBMITTED", "SUBMITTED"),
    ("validate_content", "SUBMITTED", "VALIDATED"),
    ("reject_content", "SUBMITTED", "ARCHIVED"),
    ("invalidate_content", "VALIDATED", "DRAFT"),
    ("abandon", "VALIDATED", "ARCHIVED"),
    ("auto_archive", "SUBMITTED", "ARCHIVED"),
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
        sequence = self.make_sequence(status="DRAFT")
        self.make_quiz(self.make_session(sequence))
        workflow.apply(sequence, "submit_content", self.designer)
        sequence.refresh_from_db()
        self.assertIsNotNone(sequence.submitted_at)

    def test_validation_stamps_the_sequence(self):
        sequence = self.make_sequence(status="SUBMITTED")
        workflow.apply(sequence, "validate_content", self.regulator)
        sequence.refresh_from_db()
        self.assertIsNotNone(sequence.validated_at)
        self.assertIsNone(sequence.submitted_at)

    def test_validation_clears_unreviewed_changes(self):
        sequence = self.make_sequence(
            status="SUBMITTED",
            has_unreviewed_changes=True,
        )
        workflow.apply(sequence, "validate_content", self.regulator)
        sequence.refresh_from_db()
        self.assertFalse(sequence.has_unreviewed_changes)

    def test_invalidation_clears_the_validation_date(self):
        sequence = self.make_sequence(status="VALIDATED", validated_at=timezone.now())
        workflow.apply(sequence, "invalidate_content", self.regulator)
        sequence.refresh_from_db()
        self.assertIsNone(sequence.validated_at)

    def test_second_review_keeps_the_submission_date(self):
        submitted = timezone.now() - timedelta(days=1)
        sequence = self.make_sequence(status="SUBMITTED", submitted_at=submitted)
        workflow.apply(sequence, "request_second_review", self.regulator)
        sequence.refresh_from_db()
        self.assertEqual(sequence.submitted_at, submitted)


class ValidationFlagsTests(RevisetechTestCase):
    def test_validating_a_sequence_validates_sessions_and_links(self):
        sequence = self.make_sequence(status="SUBMITTED")
        session = self.make_session(sequence)
        quiz = self.make_quiz(session)
        link = SessionActivity.objects.get(session=session, activity=quiz)

        workflow.apply(sequence, "validate_content", self.regulator)

        session.refresh_from_db()
        link.refresh_from_db()
        self.assertTrue(session.is_validated)
        self.assertEqual(session.validated_by, self.regulator)
        self.assertIsNotNone(session.validated_at)
        self.assertTrue(link.is_validated)
        self.assertEqual(link.validated_by, self.regulator)
        self.assertIsNotNone(link.validated_at)

    def test_invalidating_a_sequence_clears_sessions_and_links(self):
        sequence = self.make_sequence(
            status="VALIDATED",
            validated_at=timezone.now(),
        )
        session = self.make_session(sequence, is_validated=True)
        quiz = self.make_quiz(session)
        link = SessionActivity.objects.get(session=session, activity=quiz)
        SessionActivity.objects.filter(pk=link.pk).update(
            is_validated=True,
            validated_by=self.regulator,
            validated_at=timezone.now(),
        )

        workflow.apply(sequence, "invalidate_content", self.regulator)

        session.refresh_from_db()
        link.refresh_from_db()
        self.assertFalse(session.is_validated)
        self.assertIsNone(session.validated_by)
        self.assertIsNone(session.validated_at)
        self.assertFalse(link.is_validated)
        self.assertIsNone(link.validated_by)
        self.assertIsNone(link.validated_at)