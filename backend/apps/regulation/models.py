from django.conf import settings
from django.db import models

from apps.pedagogy.models import Sequence


class ReviewAction(models.Model):
    """
    Logs every devalidation or rejection action made by a regulator.
    """
    ACTION_TYPES = [
        ('SUBMIT_CONTENT', "Soumission du contenu"),
        ('CANCEL_SUBMISSION', "Annulation de la soumission"),
        ('VALIDATE_CONTENT', "Validation du contenu"),
        ('REQUEST_SECOND_REVIEW', "Demande de second avis"),
        ('REJECT_CONTENT', "Rejet du contenu"),
        ('INVALIDATE_CONTENT', "Annulation de la validation"),
        ('ABANDON', "Abandon"),
        ('AUTO_ARCHIVE', "Archivage automatique"),
        ('ADJUST_VALIDATION', "Ajustement de la validation"),
        # Hérités du cycle de vie précédent, conservés jusqu'au lot 8.
        ('INVALIDATE_INTENT', "Annulation de l'intention"),
        ('PUBLISH', "Publication"),
        ('UNPUBLISH', "Dépublication"),
    ]
    
    REASONS = [
        ('NOT_RELEVANT', 'Non pertinente'),
        ('ALREADY_DONE', 'Déjà réalisée par un autre enseignant'),
        ('ERROR', 'Erreur dans le contenu'),
        ('OTHER', 'Autre'),
    ]

    sequence = models.ForeignKey(Sequence, on_delete=models.CASCADE, related_name="review_actions", verbose_name="Séquence")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, verbose_name="Régulateur")
    action_type = models.CharField(max_length=30, choices=ACTION_TYPES, verbose_name="Type d'action")
    reason = models.CharField(max_length=20, choices=REASONS, verbose_name="Motif")
    comment = models.TextField(verbose_name="Commentaire")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Date")

    class Meta:
        verbose_name = "Action de révision"
        verbose_name_plural = "Actions de révision"
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.get_action_type_display()} - {self.sequence.name} par {self.user.username if self.user else 'Inconnu'}"