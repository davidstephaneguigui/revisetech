from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models.functions import Coalesce
from django.urls import reverse
from django.utils import timezone

from apps.core.models import Notification
from apps.pedagogy.models import Sequence
from apps.regulation import workflow


class Command(BaseCommand):
    help = "Warn creators at J-7 and J-24h and archive stale submitted sequences."

    def handle(self, *args, **kwargs):
        now = timezone.now()
        sequences = (
            Sequence.objects.annotate(
                reference_date=Coalesce("submitted_at", "created_at"),
            )
            .filter(status="SUBMITTED")
            .select_related("creator")
        )
        archived_count = 0
        notice_count = 0

        for sequence in sequences:
            deadline = sequence.reference_date + timedelta(days=90)

            if deadline <= now:
                workflow.apply(sequence, "auto_archive", None)
                archived_count += 1
                continue

            if sequence.creator is None:
                continue

            remaining = deadline - now
            if remaining <= timedelta(days=1):
                kind = Notification.Kind.ARCHIVE_24_HOURS
                key = f"archive-{sequence.pk}-24h"
                title = "Archivage automatique dans 24 heures"
            elif remaining <= timedelta(days=7):
                kind = Notification.Kind.ARCHIVE_7_DAYS
                key = f"archive-{sequence.pk}-7d"
                title = "Archivage automatique dans 7 jours"
            else:
                continue

            _, created = Notification.objects.get_or_create(
                recipient=sequence.creator,
                key=key,
                defaults={
                    "kind": kind,
                    "title": title,
                    "message": (
                        f"La séquence « {sequence.name} » sera archivée "
                        f"automatiquement le {deadline.strftime('%d/%m/%Y')} "
                        "si elle reste soumise."
                    ),
                    "link": reverse("manage_sequence", args=[sequence.pk]),
                },
            )
            notice_count += int(created)

        if archived_count:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Archived {archived_count} submitted sequence(s)."
                )
            )
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    "No submitted sequence needed archiving today."
                )
            )
        if notice_count:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Created {notice_count} archive notice(s)."
                )
            )