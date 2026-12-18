from django.core.management.base import BaseCommand, CommandError
from openai import OpenAIError

from ai_services.services import DeepSeekService, WrittenAnswerError


class Command(BaseCommand):
    help = "Check that the configured AI provider answers a minimal request."

    def handle(self, *args, **kwargs):
        try:
            service = DeepSeekService()
            reply = (
                service.complete(
                    "Reply with OK.",
                    "ping",
                    max_tokens=5,
                )
                or ""
            ).strip()
        except (WrittenAnswerError, OpenAIError) as error:
            raise CommandError(
                f"AI provider check failed: {error}"
            ) from error

        if not reply:
            raise CommandError("AI provider check failed: empty reply.")

        self.stdout.write(
            self.style.SUCCESS(f"AI provider answered: {reply[:80]}")
        )