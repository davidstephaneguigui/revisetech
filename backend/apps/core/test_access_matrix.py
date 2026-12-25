"""Systematic access matrix: no 500 and no unauthorized mutation."""

import hashlib
import re

from django.apps import apps as djapps
from django.urls import URLResolver, get_resolver

from apps.authoring.models import ActivityProposal
from apps.classroom.models import Classe, Suggestion
from apps.learning.models import Result, WhiteboardSubmission
from apps.pedagogy.models import Activity
from apps.testing import RevisetechTestCase

SKIP = re.compile(r"^(admin/|\^media|static|i18n|logout|login|healthz)")

# Allowed changes in this fixture: a designer handles the proposal and the
# student clears or reads their own suggestions.
ALLOWED_MUTATIONS = {
    ("concB", "designer/proposals/<int:proposal_id>/<str:action>/"),
    ("regul", "designer/proposals/<int:proposal_id>/<str:action>/"),
    ("eleveA", "eleve/api/suggestions/read/"),
    ("eleveA", "eleve/api/suggestions/clear/"),
}


def routes():
    out = []

    def walk(patterns, prefix=""):
        for entry in patterns:
            if isinstance(entry, URLResolver):
                walk(entry.url_patterns, prefix + str(entry.pattern))
            else:
                out.append((prefix + str(entry.pattern), entry.name))

    walk(get_resolver().url_patterns)
    return out


def snapshot():
    digest = hashlib.sha256()
    for model in djapps.get_models():
        if model._meta.app_label in ("sessions", "admin", "contenttypes"):
            continue
        for row in model.objects.order_by("pk").values():
            row.pop("last_login", None)
            digest.update(repr(sorted(row.items())).encode())
    return digest.hexdigest()


class AccessMatrixTests(RevisetechTestCase):
    def test_matrix(self):
        seq_draft = self.make_sequence(status="DRAFT", name="Brouillon A")
        ses_draft = self.make_session(seq_draft)
        quiz_draft = self.make_quiz(
            ses_draft, title="Quiz brouillon A", creator=self.designer
        )
        seq_validated, ses_validated, quiz_validated = self.make_published_quiz(
            questions=1
        )
        local = Activity.objects.create(
            title="Locale A",
            activity_type="QUIZ",
            is_local=True,
            classe=self.classe,
            creator=self.teacher,
        )
        local.sessions.add(ses_validated)
        Result.objects.create(
            student=self.student,
            activity=quiz_validated,
            score=1,
            max_score=1,
        )
        whiteboard = Activity.objects.create(
            title="Tableau A",
            activity_type="WHITEBOARD",
        )
        whiteboard.sessions.add(ses_validated)
        WhiteboardSubmission.objects.create(
            student=self.student,
            activity=whiteboard,
            snapshot={"elements": []},
        )
        suggestion = Suggestion.objects.create(
            teacher=self.teacher,
            student=self.student,
            activity=quiz_validated,
            message="m",
        )
        other_class = Classe.objects.create(
            name="B",
            level="6ème",
            specialty="G",
            main_teacher=self.other_teacher,
        )
        other_class.students.add(self.outsider)
        proposal = ActivityProposal.objects.create(
            activity=local,
            teacher=self.teacher,
        )

        def fill(pattern):
            teacherish = pattern.startswith(
                (
                    "teacher/",
                    "eleve/",
                    "suggestion",
                    "activite",
                    "seance",
                    "sequence",
                    "matiere",
                    "chapitre",
                )
            )
            values = {
                "sequence_id": (
                    seq_validated.id if teacherish else seq_draft.id
                ),
                "sequence_id_1": seq_validated.id,
                "session_id": (
                    ses_validated.id if teacherish else ses_draft.id
                ),
                "activity_id": (
                    whiteboard.id
                    if "whiteboard" in pattern
                    else (
                        local.id
                        if "local" in pattern
                        or ("edit" in pattern and teacherish)
                        else quiz_validated.id
                    )
                )
                if teacherish
                else quiz_draft.id,
                "class_id": self.classe.id,
                "student_id": self.student.id,
                "chapter_id": self.chapter.id,
                "subject_id": self.subject.id,
                "question_id": quiz_draft.questions.first().id,
                "suggestion_id": suggestion.id,
                "proposal_id": proposal.id,
                "direction": "up",
                "kind": "sequence",
                "action": "accept",
            }

            def replace(match):
                return str(values.get(match.group(1), 1))

            return "/" + re.sub(r"<(?:\w+:)?(\w+)>", replace, pattern)

        profiles = {
            "anon": None,
            "eleveB": self.outsider,
            "ensB": self.other_teacher,
            "concB": self.other_designer,
            "regul": self.regulator,
            "eleveA": self.student,
        }
        errors = []
        mutation_failures = []
        checked = 0
        self.client.raise_request_exception = False

        for pattern, name in routes():
            if (
                SKIP.match(pattern)
                or pattern.startswith("^")
                or "^" in pattern
            ):
                continue
            url = fill(pattern)
            for who, user in profiles.items():
                self.client.logout()
                if user is not None:
                    self.client.force_login(user)
                self.client.raise_request_exception = False
                get_response = self.client.get(url)
                before = snapshot()
                post_response = self.client.post(url, {})
                changed = snapshot() != before
                checked += 1
                if (
                    get_response.status_code >= 500
                    or post_response.status_code >= 500
                ):
                    errors.append(
                        (
                            pattern,
                            name,
                            who,
                            get_response.status_code,
                            post_response.status_code,
                        )
                    )
                if changed and (who, pattern) not in ALLOWED_MUTATIONS:
                    mutation_failures.append(
                        (
                            pattern,
                            name,
                            who,
                            get_response.status_code,
                            post_response.status_code,
                        )
                    )

        self.assertGreater(checked, 500)
        self.assertEqual(errors, [])
        self.assertEqual(mutation_failures, [])
