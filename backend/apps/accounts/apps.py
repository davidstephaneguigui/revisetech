from django.apps import AppConfig
from django.db.models.signals import post_migrate


def grant_administrator_permissions(sender, using="default", **kwargs):
    """Le groupe Administrateur porte toutes les permissions de l'admin.

    Branché sans `sender` : `post_migrate` est émis une fois par application,
    et les permissions d'une application sont créées par son propre envoi. Se
    brancher sur `apps.accounts` ne verrait que les permissions des
    applications précédentes. Le gestionnaire est donc idempotent et rejoue
    pour chacune ; le dernier envoi pose l'état complet.
    """
    from django.contrib.auth.models import Group, Permission

    group, _ = Group.objects.using(using).get_or_create(name="Administrateur")
    group.permissions.set(Permission.objects.using(using).all())


class AccountsConfig(AppConfig):
    name = 'apps.accounts'

    def ready(self):
        post_migrate.connect(grant_administrator_permissions)