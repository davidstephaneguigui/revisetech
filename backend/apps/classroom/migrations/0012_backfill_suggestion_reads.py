# Recopie des lectures avant la suppression du champ is_read.

from django.db import migrations


def copy_read_flags(apps, schema_editor):
    """Recopie les suggestions lues dans SuggestionRead."""
    Suggestion = apps.get_model('classroom', 'Suggestion')
    SuggestionRead = apps.get_model('classroom', 'SuggestionRead')
    SuggestionRead.objects.bulk_create(
        SuggestionRead(suggestion_id=pk, student_id=student_id)
        for pk, student_id in Suggestion.objects.filter(is_read=True)
        .values_list('pk', 'student_id')
    )


class Migration(migrations.Migration):

    dependencies = [
        ('classroom', '0011_suggestionread_remove_suggestion_is_read_and_more'),
    ]

    operations = [
        migrations.RunPython(copy_read_flags, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name='suggestion',
            name='is_read',
        ),
    ]