"""Bascule les statuts existants vers les quatre états du cycle de vie.

La correspondance est celle du journal du 23 novembre. Elle n'est pas
réversible à l'identique (plusieurs codes d'origine se confondent dans
`EN_COURS`), mais l'inverse produit toujours un statut valide.
"""

from django.db import migrations

SEQUENCE_STATUS_MAP = {
    "DRAFT": "EN_COURS",
    "PENDING": "EN_COURS",
    "VALIDATED": "EN_COURS",
    "UNPUBLISHED": "EN_COURS",
    "CONTENT_PENDING": "SOUMISE",
    "PENDING_PUBLISHING": "SOUMISE",
    "CONTENT_VALIDATED": "VALIDEE",
    "PUBLISHED": "VALIDEE",
    "ARCHIVED": "ARCHIVEE",
    "REJECTED": "ARCHIVEE",
}

# Valeur de repli pour le retour arrière : un seul code par état cible.
REVERSE_MAP = {
    "EN_COURS": "DRAFT",
    "SOUMISE": "CONTENT_PENDING",
    "VALIDEE": "CONTENT_VALIDATED",
    "ARCHIVEE": "ARCHIVED",
}


def forwards(apps, schema_editor):
    Sequence = apps.get_model("pedagogy", "Sequence")
    Session = apps.get_model("pedagogy", "Session")

    for old_status, new_status in SEQUENCE_STATUS_MAP.items():
        Sequence.objects.filter(status=old_status).update(status=new_status)

    remaining = set(Sequence.objects.values_list("status", flat=True).distinct())
    unknown = remaining - set(SEQUENCE_STATUS_MAP.values())
    if unknown:
        raise RuntimeError(
            f"Statuts de séquence non traduits : {sorted(unknown)}"
        )

    # Une séance publiée était validée de fait : on reporte l'information.
    Session.objects.filter(status="PUBLISHED").update(is_validated=True)
    # Les séances d'une séquence validée font partie du contenu validé.
    Session.objects.filter(sequence__status="VALIDEE").update(is_validated=True)


def backwards(apps, schema_editor):
    Sequence = apps.get_model("pedagogy", "Sequence")
    Session = apps.get_model("pedagogy", "Session")

    for new_status, old_status in REVERSE_MAP.items():
        Sequence.objects.filter(status=new_status).update(status=old_status)

    Session.objects.update(is_validated=False)


class Migration(migrations.Migration):

    dependencies = [
        ("pedagogy", "0024_sequence_lifecycle_fields"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
