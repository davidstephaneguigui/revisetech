from django.db import models


class ActivityProposal(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'En attente'),
        ('ACCEPTED', 'Acceptée'),
        ('REJECTED', 'Refusée'),
    ]
    
    activity = models.ForeignKey(
        'pedagogy.Activity', 
        on_delete=models.CASCADE, 
        related_name='authoring_proposals' # <-- Le nom unique
    )
    teacher = models.ForeignKey(
        'accounts.User', 
        on_delete=models.CASCADE,
        related_name='authoring_proposals' # <-- Le nom unique
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Proposition : {self.activity.title} par {self.teacher.username}"


class SequenceCollaboration(models.Model):
    """Demande de participation d'un concepteur à une séquence.

    Une ligne acceptée fait de `user` un coauteur : c'est cette table, et non
    `Sequence.creator`, qui définira l'authorship au lot 2.
    """

    class Status(models.TextChoices):
        PENDING = "PENDING", "Demandée"
        ACCEPTED = "ACCEPTED", "Acceptée"
        REFUSED = "REFUSED", "Refusée"

    sequence = models.ForeignKey(
        "pedagogy.Sequence",
        on_delete=models.CASCADE,
        related_name="collaborations",
        verbose_name="Séquence",
    )
    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="sequence_collaborations",
        verbose_name="Concepteur",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        verbose_name="Statut",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Demandée le")
    decided_at = models.DateTimeField(null=True, blank=True, verbose_name="Décidée le")
    decided_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="decided_collaborations",
        verbose_name="Décidée par",
    )

    class Meta:
        verbose_name = "Collaboration"
        verbose_name_plural = "Collaborations"
        constraints = [
            models.UniqueConstraint(
                fields=["sequence", "user"],
                name="unique_collaboration_per_sequence",
            )
        ]

    def __str__(self):
        return f"{self.user} — {self.sequence} ({self.get_status_display()})"