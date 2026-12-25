"""Non-regression snapshot: what each role can view and administer.

The command writes to a JSON file the actual scope of five representative
accounts before the lifecycle refactor:

- the student: visible sequences and activities, progress, and the answer of
  ``can_student_access_activity`` for *every* activity in the database;
- the teacher: for each class, assigned sequences, still-assignable ones,
  included sessions and enabled activities;
- the designer: their editable sequences, those of others they can view,
  and the number of pending activity proposals;
- a second designer: same scope, to check authorship control
  (today ``creator=request.user``, tomorrow an authorship test);
- the regulator: instruction, second-review and publishing queues.

Run again after each step with ``--compare``, the command reports any
difference as a unified diff.
"""

import difflib
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count
from django.test import Client, override_settings
from django.test.utils import setup_test_environment
from django.urls import reverse

from apps.accounts.decorators import ROLE_DEFAULTS
from apps.accounts.models import User
from apps.authoring.models import ActivityProposal
from apps.classroom.models import ActivitySelection, Classe, SessionCompletion
from apps.classroom.utils import can_student_access_activity, get_assignable_sequences
from apps.pedagogy.models import Activity, Sequence

SCHEMA_VERSION = 1

def users_with_role(role):
    """Accounts whose groups are exactly those of the role.

    Selecting on a single group is no longer enough: every account now has the Élève group.
    """
    names = ROLE_DEFAULTS[role]
    users = User.objects.all()
    for name in names:
        users = users.filter(groups__name=name)
    extra = [name for name in ROLE_DEFAULTS["Administrateur"] if name not in names]
    if extra:
        users = users.exclude(groups__name__in=extra)
    return users

# Statuses in which a designer can still change the structure.
# This is the rule applied by `authoring.views.sequences.session_construction_guide`.
EDITABLE_STATUSES = ("DRAFT",)


class Command(BaseCommand):
    help = "Enregistre ou compare le périmètre réel des comptes de référence."

    def add_arguments(self, parser):
        parser.add_argument(
            "--output",
            type=Path,
            help="Fichier JSON où écrire la photo.",
        )
        parser.add_argument(
            "--compare",
            type=Path,
            help="Photo de référence à laquelle comparer l'état actuel.",
        )
        parser.add_argument(
            "--student",
            help="Nom du compte élève (par défaut : celui qui a le plus de résultats).",
        )

    def handle(self, *args, **options):
        output = options["output"]
        compare = options["compare"]
        if not output and not compare:
            raise CommandError("Indiquez au moins --output ou --compare.")

        if compare and not compare.exists():
            raise CommandError(f"Photo de référence introuvable : {compare}")

        # Template context is only captured when the test
        # environment is installed (it wires the
        # `template_rendered` signal). Under the test suite it already is and Django
        # refuse un second appel.
        try:
            setup_test_environment()
        except RuntimeError:
            pass

        snapshot = self.build_snapshot(options["student"])

        if output:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(self.serialize(snapshot), encoding="utf-8")
            self.stdout.write(f"Photo écrite dans {output}")

        if compare:
            expected = json.loads(compare.read_text(encoding="utf-8"))
            self.compare(expected, snapshot)

    # ------------------------------------------------------------------ photo

    def build_snapshot(self, student_username=None):
        personas = self.pick_personas(student_username)

        # The test client announces itself with host name "testserver"; signed
        # cookie sessions avoid writing rows to the session
        # table on each run. Logging in must happen *after*
        # switching the engine, otherwise the cookie is no longer readable.
        with override_settings(
            ALLOWED_HOSTS=["testserver"],
            SESSION_ENGINE="django.contrib.sessions.backends.signed_cookies",
        ):
            clients = {
                role: self.logged_in_client(user) for role, user in personas.items()
            }
            return {
                "schema": SCHEMA_VERSION,
                "personas": {role: user.pk for role, user in personas.items()},
                "student": self.student_snapshot(personas["student"], clients["student"]),
                "teacher": self.teacher_snapshot(personas["teacher"], clients["teacher"]),
                "designer": self.designer_snapshot(
                    personas["designer"], clients["designer"]
                ),
                "other_designer": self.designer_snapshot(
                    personas["other_designer"], clients["other_designer"]
                ),
                "regulator": self.regulator_snapshot(
                    personas["regulator"], clients["regulator"]
                ),
            }

    def logged_in_client(self, user):
        client = Client()
        client.force_login(user)
        return client

    # --------------------------------------------------------------- personas

    def pick_personas(self, student_username=None):
        """Choose a representative account per column of the visibility table.

        The two designers are distinct: the second is used to check authorship
        control, the cornerstone of the refactor.
        """
        designer = self.top_user("Concepteur", "created_sequences")
        other_designer = self.top_user(
            "Concepteur", "created_sequences", exclude={designer.pk}
        )
        return {
            "student": self.pick_student(student_username),
            "teacher": self.top_user("Enseignant", "main_classes"),
            "designer": designer,
            "other_designer": other_designer,
            "regulator": self.top_user("Régulateur", "pk"),
        }

    def top_user(self, role, order_field, exclude=()):
        users = users_with_role(role).exclude(pk__in=exclude)
        if order_field == "pk":
            user = users.order_by("pk").first()
        else:
            user = users.annotate(n=Count(order_field)).order_by("-n", "pk").first()
        if user is None:
            raise CommandError(f"Aucun compte avec le rôle {role!r}.")
        return user

    def pick_student(self, username):
        students = users_with_role("Élève")
        if username:
            student = students.filter(username=username).first()
            if student is None:
                raise CommandError(f"{username!r} n'est pas un compte élève.")
            return student

        student = (
            students.annotate(results_count=Count("results"))
            .order_by("-results_count", "pk")
            .first()
        )
        if student is None:
            raise CommandError("Aucun compte élève en base : impossible de photographier.")
        return student

    # ---------------------------------------------------------------- student

    def student_snapshot(self, student, client):
        sequences = self.get_json(client, "/eleve/api/sequences/")
        activities = {
            str(sequence["id"]): self.get_activity_ids(client, sequence["id"])
            for sequence in sequences
        }
        progression = self.get_json(client, "/eleve/api/score/")

        return {
            "username": student.username,
            "sequences": [sequence["id"] for sequence in sequences],
            "activities": activities,
            "progression": progression,
            "access": {
                str(activity.pk): can_student_access_activity(student, activity)
                for activity in Activity.objects.order_by("pk")
            },
        }

    def get_json(self, client, path):
        response = client.get(path)
        if response.status_code != 200:
            raise CommandError(f"GET {path} a répondu {response.status_code}.")
        return response.json()

    def get_activity_ids(self, client, sequence_id):
        """Activity ids of a sequence, sorted and deduplicated.

        The API returns one row per (activity, session) pair: an activity linked to two sessions of the same sequence would appear twice.
        """
        payload = self.get_json(client, f"/eleve/api/sequences/{sequence_id}/activities/")
        return sorted({item["id"] for item in payload})

    # ----------------------------------------------------------- enseignant

    def teacher_snapshot(self, teacher, client):
        """Teacher scope: assignment per class and programme.

        Assigned and assignable sequences come from the class page, hence from `get_assignable_sequences`: this is the rule we want to see change consciously.
        """
        classes = []
        assignable = get_assignable_sequences(teacher)
        for classe in Classe.objects.filter(main_teacher=teacher).order_by("pk"):
            context = self.get_context(client, reverse("class_detail", args=[classe.pk]))
            classes.append(
                {
                    "id": classe.pk,
                    "assigned_sequences": sorted(
                        sequence.pk for sequence in context["assigned_sequences"]
                    ),
                    "available_sequences": sorted(
                        assignable.exclude(
                            pk__in=classe.sequences.values_list("pk", flat=True)
                        ).values_list("pk", flat=True)
                    ),
                    "included_sessions": sorted(
                        SessionCompletion.objects.filter(
                            classe=classe, is_included=True
                        ).values_list("session_id", flat=True)
                    ),
                    "used_activities": sorted(
                        ActivitySelection.objects.filter(
                            classe=classe, is_used=True
                        ).values_list("activity_id", flat=True)
                    ),
                }
            )
        return {"classes": classes}

    # ----------------------------------------------------------- concepteur

    def designer_snapshot(self, designer, client):
        """Designer scope, read from their workshop page.

        The page only shows chapters containing at least one of their sequences; other sequences in those chapters appear read-only. `editable` follows the structure-locking rule.
        """
        context = self.get_context(client, reverse("designer_dashboard"))
        mine, others = [], []
        for section in context["sequence_sections"]:
            target = mine if section["key"] == "mine" else others
            for block in section["chapters"]:
                target.extend(sequence.pk for sequence in block["sequences"])
        context = self.get_context(client, reverse("designer_dashboard"))
        mine, others = [], []
        for section in context["sequence_sections"]:
            target = mine if section["key"] == "mine" else others
            for block in section["chapters"]:
                target.extend(sequence.pk for sequence in block["sequences"])
        for sequence in context.get("submitted_sequences", []):
            mine.append(sequence.pk)

        return {
            "mine": sorted(mine),
            "others": sorted(others),
            "editable": sorted(
                Sequence.objects.filter(
                    creator=designer, status__in=EDITABLE_STATUSES
                ).values_list("pk", flat=True)
            ),
            "pending_proposals": ActivityProposal.objects.filter(
                status="PENDING"
            ).count(),
        }

    # ------------------------------------------------------------ regulator

    def regulator_snapshot(self, regulator, client):
        """Regulator instruction queues, read from their two pages."""
        buckets = {
            "pending_contents": [],
            "second_reviews": [],
            "published": [],
            "all": [],
        }
        context = self.get_context(client, reverse("regulator_to_validate"))
        for tab in context["chapter_tabs"]:
            for key in ("pending_contents", "second_reviews"):
                buckets[key].extend(sequence.pk for sequence in tab[key])
            buckets["all"].extend(sequence.pk for sequence in tab["all_sequences"])
        context = self.get_context(client, reverse("regulator_validated"))
        for tab in context["chapter_tabs"]:
            buckets["published"].extend(
                sequence.pk for sequence in tab["published"]
            )
        return {key: sorted(set(values)) for key, values in buckets.items()}

    # ------------------------------------------------------------------ outils

    def get_context(self, client, path):
        response = client.get(path)
        if response.status_code != 200:
            raise CommandError(f"GET {path} a répondu {response.status_code}.")
        if response.context is None:
            raise CommandError(f"GET {path} n'a pas produit de contexte de template.")
        return response.context

    # -------------------------------------------------------------- comparaison

    def serialize(self, snapshot):
        return json.dumps(snapshot, indent=2, sort_keys=True, ensure_ascii=False) + "\n"

    def compare(self, expected, actual):
        expected_text = self.serialize(expected)
        actual_text = self.serialize(actual)
        if expected_text == actual_text:
            self.stdout.write(self.style.SUCCESS("Visibilité identique à la photo de référence."))
            return

        for line in difflib.unified_diff(
            expected_text.splitlines(),
            actual_text.splitlines(),
            fromfile="attendu",
            tofile="actuel",
            lineterm="",
        ):
            self.stderr.write(line)
        raise CommandError("La visibilité a changé : voir le diff ci-dessus.")
