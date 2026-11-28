"""Crée le lien traversant séance/activité et recopie les liens existants.

Django refuse de transformer un `ManyToManyField` en relation `through` par
un simple `AlterField`. On sépare donc l'état et la base : la table de
jointure automatique est recréée en mémoire comme `SessionActivity`, ses
lignes sont recopiées, puis l'ancienne table est supprimée.

Cette migration est volontairement non réversible : revenir en arrière
demanderait de reconstruire la table automatique et de reperdre la
validation portée par `SessionActivity`. La sauvegarde
`misc/logs/snapshots/pre-lifecycle.sql` joue ce rôle.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

OLD_LINKS_TABLE = "pedagogy_activity_sessions"


def copy_activity_links(apps, schema_editor):
    Activity = apps.get_model("pedagogy", "Activity")
    SessionActivity = apps.get_model("pedagogy", "SessionActivity")
    old_links = Activity.sessions.through

    rows = old_links.objects.values_list("session_id", "activity_id", "activity__status")
    SessionActivity.objects.bulk_create(
        [
            SessionActivity(
                session_id=session_id,
                activity_id=activity_id,
                is_validated=(status == "PUBLISHED"),
            )
            for session_id, activity_id, status in rows
        ]
    )


def drop_old_links_table(apps, schema_editor):
    schema_editor.execute(f"DROP TABLE {schema_editor.quote_name(OLD_LINKS_TABLE)}")


class Migration(migrations.Migration):

    dependencies = [
        ('pedagogy', '0025_migrate_sequence_statuses'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='SessionActivity',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('is_validated', models.BooleanField(default=False, verbose_name='Activité validée')),
                ('validated_at', models.DateTimeField(blank=True, null=True, verbose_name='Validée le')),
                ('activity', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='session_activities', to='pedagogy.activity', verbose_name='Activité')),
                ('session', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='session_activities', to='pedagogy.session', verbose_name='Séance')),
                ('validated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='validated_session_activities', to=settings.AUTH_USER_MODEL, verbose_name='Validée par')),
            ],
            options={
                'verbose_name': 'Activité de séance',
                'verbose_name_plural': 'Activités de séance',
            },
        ),
        migrations.RunPython(copy_activity_links),
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AlterField(
                    model_name='activity',
                    name='sessions',
                    field=models.ManyToManyField(blank=True, related_name='activities', through='pedagogy.SessionActivity', to='pedagogy.session', verbose_name='Séances associées'),
                ),
            ],
            database_operations=[
                migrations.RunPython(drop_old_links_table),
            ],
        ),
        migrations.AddConstraint(
            model_name='sessionactivity',
            constraint=models.UniqueConstraint(fields=('session', 'activity'), name='unique_activity_per_session'),
        ),
    ]
