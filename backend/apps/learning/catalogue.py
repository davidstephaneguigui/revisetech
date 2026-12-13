"""Le référentiel validé, lu sans passer par une classe.

L'élève fictif n'a pas de classe : les règles de `classroom.utils` ne peuvent
pas s'appliquer. Ici, la visibilité se lit dans la seule hiérarchie de
validation — séquence validée, séance validée, lien validé — et les activités
locales, qui appartiennent à une classe, en sont exclues.
"""

from apps.pedagogy.models import Activity, Sequence


def catalogue_sequences():
    """Les séquences validées du référentiel."""
    return Sequence.objects.filter(status="VALIDEE", needs_second_review=False)


def _validated_activities():
    return Activity.objects.filter(
        is_local=False,
        session_activities__session__sequence__status="VALIDEE",
        session_activities__session__sequence__needs_second_review=False,
        session_activities__session__is_validated=True,
        session_activities__is_validated=True,
    )


def catalogue_activities(sequence):
    """Les activités globales validées d'une séquence validée."""
    return _validated_activities().filter(
        session_activities__session__sequence=sequence
    ).distinct()


def catalogue_all_activities():
    """Toutes les activités globales validées du référentiel."""
    return _validated_activities().distinct()


def can_catalogue_access_activity(activity):
    """Une activité est du catalogue si elle est globale et validée partout."""
    if activity.is_local:
        return False
    return _validated_activities().filter(pk=activity.pk).exists()