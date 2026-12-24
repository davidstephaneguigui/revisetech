from django.db import migrations, models

STATUS_TO_ENGLISH = {
    "EN_COURS": "DRAFT",
    "SOUMISE": "SUBMITTED",
    "VALIDEE": "VALIDATED",
    "ARCHIVEE": "ARCHIVED",
}
STATUS_TO_FRENCH = {
    value: key for key, value in STATUS_TO_ENGLISH.items()
}


def move_statuses(apps, mapping):
    Sequence = apps.get_model("pedagogy", "Sequence")
    for old, new in mapping.items():
        Sequence.objects.filter(status=old).update(status=new)


def forwards(apps, schema_editor):
    move_statuses(apps, STATUS_TO_ENGLISH)


def backwards(apps, schema_editor):
    move_statuses(apps, STATUS_TO_FRENCH)


class Migration(migrations.Migration):
    dependencies = [
        ("pedagogy", "0043_alter_question_question_type"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
        migrations.AlterField(
            model_name="sequence",
            name="status",
            field=models.CharField(
                choices=[
                    ("DRAFT", "En cours"),
                    ("SUBMITTED", "Soumise"),
                    ("VALIDATED", "Validée"),
                    ("ARCHIVED", "Archivée"),
                ],
                default="DRAFT",
                max_length=20,
                verbose_name="Statut",
            ),
        ),
    ]