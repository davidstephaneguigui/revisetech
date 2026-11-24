from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.pedagogy.models import Sequence
from apps.regulation import workflow


class Command(BaseCommand):
    help = "Archive the sequences submitted for more than 90 days."

    def handle(self, *args, **kwargs):
        cutoff = timezone.now() - timedelta(days=90)
        stale = Sequence.objects.annotate(
            reference_date=Coalesce("submitted_at", "created_at"),
        ).filter(status="SOUMISE", reference_date__lt=cutoff)

        count = 0
        for sequence in stale:
            workflow.apply(sequence, "auto_archive", None)
            count += 1

        if count:
            self.stdout.write(self.style.SUCCESS(f"Archived {count} submitted sequence(s)."))
        else:
            self.stdout.write(self.style.SUCCESS("No submitted sequence needed archiving today."))