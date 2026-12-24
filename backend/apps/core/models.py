from django.conf import settings
from django.db import models


class Notification(models.Model):
    """Store a persistent notice addressed to one account."""

    class Kind(models.TextChoices):
        ARCHIVE_7_DAYS = "ARCHIVE_7", "Archivage dans 7 jours"
        ARCHIVE_24_HOURS = "ARCHIVE_24H", "Archivage dans 24 heures"
        INFO = "INFO", "Information"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
        verbose_name="Destinataire",
    )
    kind = models.CharField(
        max_length=20,
        choices=Kind.choices,
        default=Kind.INFO,
        verbose_name="Type",
    )
    title = models.CharField(max_length=200, verbose_name="Titre")
    message = models.TextField(blank=True, verbose_name="Message")
    link = models.CharField(max_length=255, blank=True, verbose_name="Lien")
    key = models.CharField(max_length=120, verbose_name="Clé de déduplication")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Créée le")
    read_at = models.DateTimeField(null=True, blank=True, verbose_name="Lue le")

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["recipient", "key"],
                name="unique_notification_key_per_recipient",
            )
        ]
        verbose_name = "Notification"
        verbose_name_plural = "Notifications"

    def __str__(self):
        return f"{self.recipient} — {self.title}"