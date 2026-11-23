"""Matrice des transitions du cycle de vie d'une séquence."""

from apps.regulation import workflow
from apps.testing import RevisetechTestCase

# Ce que le journal du 23/11 fixe, action par action.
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
