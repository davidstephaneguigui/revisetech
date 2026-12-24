from apps.pedagogy.services import clone_activity as clone_activity_service


def clone_activity(original, *, creator, classe=None):
    """Copy a global activity into a class-local activity."""
    return clone_activity_service(
        original,
        creator=creator,
        is_local=True,
        classe=classe,
    )