from django.apps import AppConfig
from django.db.models.signals import post_migrate


def grant_administrator_permissions(sender, using="default", **kwargs):
    """Administrateur group carries every admin permission.

    Connected without `sender`: `post_migrate` fires once per application, and an application's permissions are created by its own emission. Connecting to `apps.accounts` would only see permissions from earlier applications. The handler is therefore idempotent and runs for each one; the last emission sets the complete state.
    """
    from django.contrib.auth.models import Group, Permission

    group, _ = Group.objects.using(using).get_or_create(name="Administrateur")
    group.permissions.set(Permission.objects.using(using).all())


class AccountsConfig(AppConfig):
    name = 'apps.accounts'

    def ready(self):
        post_migrate.connect(grant_administrator_permissions)