"""Photo de non-régression : ce qu'un élève voit réellement avant le refactor.

La commande enregistre, dans un fichier JSON, la liste des séquences et des
activités visibles par un élève, son résumé de progression, et la réponse de la
règle d'accès (`can_student_access_activity`) pour *toutes* les activités de la
base. Relancée après chaque étape du refactor avec ``--compare``, elle signale
immédiatement toute séquence ou activité perdue, ou tout accès accordé à tort.
"""

import difflib
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count
from django.test import Client, override_settings

from apps.accounts.models import User
from apps.classroom.utils import can_student_access_activity
from apps.pedagogy.models import Activity

SCHEMA_VERSION = 1
STUDENT_GROUP = "Élève"


class Command(BaseCommand):
    help = "Enregistre ou compare la visibilité réelle d'un élève."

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

        snapshot = self.build_snapshot(options["student"])

        if output:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(self.serialize(snapshot), encoding="utf-8")
            self.stdout.write(f"Photo écrite dans {output}")

        if compare:
            expected = json.loads(compare.read_text(encoding="utf-8"))
            self.compare(expected, snapshot)

    # ------------------------------------------------------------------ photo

    def build_snapshot(self, username):
        student = self.pick_student(username)
        client = Client()

        # Le client de test s'annonce sous le nom d'hôte "testserver", absent de
        # ALLOWED_HOSTS ; et les sessions en cookie signé évitent d'écrire des
        # lignes dans la table des sessions à chaque exécution.
        with override_settings(
            ALLOWED_HOSTS=["testserver"],
            SESSION_ENGINE="django.contrib.sessions.backends.signed_cookies",
        ):
            client.force_login(student)
            sequences = self.get_json(client, "/eleve/api/sequences/")
            activities = {
                str(sequence["id"]): self.get_activity_ids(client, sequence["id"])
                for sequence in sequences
            }
            progression = self.get_json(client, "/eleve/api/progression/")

        return {
            "schema": SCHEMA_VERSION,
            "personas": {"student": student.pk},
            "student": {
                "username": student.username,
                "sequences": [sequence["id"] for sequence in sequences],
                "activities": activities,
                "progression": progression,
                "access": {
                    str(activity.pk): can_student_access_activity(student, activity)
                    for activity in Activity.objects.order_by("pk")
                },
            },
        }

    def pick_student(self, username):
        students = User.objects.filter(groups__name=STUDENT_GROUP)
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

    def get_json(self, client, path):
        response = client.get(path)
        if response.status_code != 200:
            raise CommandError(f"GET {path} a répondu {response.status_code}.")
        return response.json()

    def get_activity_ids(self, client, sequence_id):
        """Identifiants d'activités d'une séquence, triés et sans doublon.

        L'API renvoie une ligne par couple (activité, séance) : une activité
        rattachée à deux séances de la même séquence apparaîtrait deux fois.
        """
        payload = self.get_json(client, f"/eleve/api/sequences/{sequence_id}/activities/")
        return sorted({item["id"] for item in payload})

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
