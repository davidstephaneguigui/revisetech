"""Serve the designer workspace over the Model Context Protocol (stdio)."""
import os

from django.core.management.base import BaseCommand, CommandError

from apps.accounts.decorators import get_user_roles
from apps.accounts.models import User
from apps.authoring.mcp_server import build_server


class Command(BaseCommand):
    help = "Run the read-only Revisetech MCP server for one designer account."

    def add_arguments(self, parser):
        parser.add_argument(
            "--user",
            default=os.environ.get("MCP_USER", ""),
            help="Designer username; defaults to the MCP_USER environment variable.",
        )

    def handle(self, *args, **options):
        username = options["user"].strip()
        if not username:
            raise CommandError("Pass a designer account with --user or MCP_USER.")
        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist:
            raise CommandError(f"Unknown account: {username}.")
        if "Concepteur" not in get_user_roles(user):
            raise CommandError(f"The account {username} does not hold the Concepteur role.")
        build_server(user).run(transport="stdio")
