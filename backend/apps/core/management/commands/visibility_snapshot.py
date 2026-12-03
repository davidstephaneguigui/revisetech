"""Photo de non-régression : ce que chaque rôle peut consulter et administrer.

La commande enregistre, dans un fichier JSON, le périmètre réel de cinq comptes
représentatifs avant le refactor du cycle de vie :

- l'élève : séquences et activités visibles, progression, et la réponse de
  ``can_student_access_activity`` pour *toutes* les activités de la base ;
- l'enseignant : pour chaque classe, les séquences prescrites, celles encore
  prescriptibles, les séances incluses et les activités activées ;
- le concepteur : ses séquences éditables, celles des autres qu'il consulte,
  et le nombre de propositions d'activités en attente ;
- un second concepteur : même périmètre, pour vérifier le contrôle d'auteur
  (aujourd'hui ``creator=request.user``, demain un test d'authorship) ;
- le régulateur : les files d'instruction, de second avis et de publication.

Relancée après chaque étape avec ``--compare``, la commande signale toute
différence sous forme de diff unifié.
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
    """Comptes dont l'ensemble des groupes est exactement celui du rôle.

    Sélectionner sur un seul groupe ne suffit plus : tous les comptes ont
    désormais le groupe Élève.
    """
    names = ROLE_DEFAULTS[role]
    users = User.objects.all()
    for name in names:
        users = users.filter(groups__name=name)
    extra = [name for name in ROLE_DEFAULTS["Administrateur"] if name not in names]
    if extra:
        users = users.exclude(groups__name__in=extra)
    return users

# Statuts dans lesquels un concepteur peut encore modifier la structure.
# C'est la règle appliquée par `authoring.views.sequences.session_construction_guide`.
EDITABLE_STATUSES = ("EN_COURS",)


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

        # Le contexte des templates n'est capturé que lorsque l'environnement
        # de test est installé (c'est lui qui branche le signal
        # `template_rendered`). Sous la suite de tests, il l'est déjà et Django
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

        # Le client de test s'annonce sous le nom d'hôte "testserver" ; les
        # sessions en cookie signé évitent d'écrire des lignes dans la table
        # des sessions à chaque exécution. La connexion doit se faire *après*
        # le changement de moteur, sinon le cookie n'est plus lisible.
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
        """Choisit un compte représentatif par colonne du tableau de visibilité.

        Les deux concepteurs sont distincts : le second sert à vérifier le
        contrôle d'auteur, pierre angulaire du refactor.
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

    # ---------------------------------------------------------------- élève

    def student_snapshot(self, student, client):
        sequences = self.get_json(client, "/eleve/api/sequences/")
        activities = {
            str(sequence["id"]): self.get_activity_ids(client, sequence["id"])
            for sequence in sequences
        }
        progression = self.get_json(client, "/eleve/api/progression/")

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
        """Identifiants d'activités d'une séquence, triés et sans doublon.

        L'API renvoie une ligne par couple (activité, séance) : une activité
        rattachée à deux séances de la même séquence apparaîtrait deux fois.
        """
        payload = self.get_json(client, f"/eleve/api/sequences/{sequence_id}/activities/")
        return sorted({item["id"] for item in payload})

    # ----------------------------------------------------------- enseignant

    def teacher_snapshot(self, teacher, client):
        """Périmètre d'un enseignant : prescription par classe et programme.

        Les séquences prescrites et prescriptibles viennent de la page de la
        classe, donc de `get_assignable_sequences` : c'est la règle qu'on veut
        voir évoluer consciemment.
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
        """Périmètre d'un concepteur, lu dans sa page d'atelier.

        La page ne montre que les chapitres qui contiennent au moins une de ses
        séquences ; les autres séquences de ces chapitres apparaissent en
        lecture. `editable` reprend la règle de verrouillage de structure.
        """
        context = self.get_context(client, reverse("designer_dashboard"))
        mine, others = [], []
        for section in context["sequence_sections"]:
            target = mine if section["key"] == "mine" else others
            for block in section["chapters"]:
                target.extend(sequence.pk for sequence in block["sequences"])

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

    # ------------------------------------------------------------ régulateur

    def regulator_snapshot(self, regulator, client):
        """Files d'instruction du régulateur, telles que sa page les découpe."""
        context = self.get_context(client, reverse("regulator_dashboard"))
        buckets = {
            "pending_intentions": [],
            "pending_contents": [],
            "second_reviews": [],
            "published": [],
            "all": [],
        }
        for tab in context["chapter_tabs"]:
            for key in ("pending_intentions", "pending_contents", "second_reviews", "published"):
                buckets[key].extend(sequence.pk for sequence in tab[key])
            buckets["all"].extend(sequence.pk for sequence in tab["all_sequences"])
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
