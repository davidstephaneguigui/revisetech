from django.conf import settings
from django.db import models

from apps.pedagogy.models import Activity, Sequence, Session


class Result(models.Model):
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="results", verbose_name="Élève")
    activity = models.ForeignKey(Activity, on_delete=models.CASCADE, related_name="results", verbose_name="Activité")
    score = models.IntegerField(verbose_name="Score obtenu")
    max_score = models.IntegerField(verbose_name="Score maximum")
    details = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="Détail de la tentative",
        help_text="Réponses, corrections et bilan par notions de la tentative.",
    )
    date_attempt = models.DateTimeField(auto_now_add=True, verbose_name="Date de la tentative")

    class Meta:
        verbose_name = "Résultat"
        verbose_name_plural = "Résultats"

    def __str__(self):
        return f"{self.student.username} - {self.activity.title} : {self.score}/{self.max_score}"


class WhiteboardSubmission(models.Model):
    """Store one student's submitted whiteboard snapshot."""

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="whiteboard_submissions",
        verbose_name="Élève",
    )
    activity = models.ForeignKey(
        Activity,
        on_delete=models.CASCADE,
        related_name="whiteboard_submissions",
        verbose_name="Activité",
    )
    snapshot = models.JSONField(
        default=dict,
        verbose_name="État du tableau",
    )
    submitted_at = models.DateTimeField(
        auto_now=True,
        verbose_name="Soumis le",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["student", "activity"],
                name="unique_whiteboard_submission",
            )
        ]
        verbose_name = "Tableau blanc rendu"
        verbose_name_plural = "Tableaux blancs rendus"

    def __str__(self):
        return f"{self.student.username} — {self.activity.title}"


class Badge(models.Model):
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="badges", verbose_name="Élève")
    sequence = models.ForeignKey(Sequence, on_delete=models.CASCADE, related_name="badges", verbose_name="Séquence")
    date_obtained = models.DateTimeField(auto_now_add=True, verbose_name="Date d'obtention")

    class Meta:
        verbose_name = "Badge"
        verbose_name_plural = "Badges"
        # Ensure a student can only have one badge per sequence
        unique_together = ('student', 'sequence')

    def __str__(self):
        return f"{self.student.username} - {self.sequence.name}"


class StudentSequencePlan(models.Model):
    """Store one student's place in the programme and its waiting state."""

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sequence_plan",
        verbose_name="Élève",
    )
    sequence = models.ForeignKey(
        Sequence,
        on_delete=models.CASCADE,
        related_name="student_plans",
        verbose_name="Séquence",
    )
    position = models.PositiveIntegerField(default=0, verbose_name="Rang")
    is_postponed = models.BooleanField(default=False, verbose_name="En attente")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["student", "sequence"], name="unique_student_sequence_plan"
            )
        ]
        verbose_name = "Place au programme"
        verbose_name_plural = "Places au programme"

    def __str__(self):
        return f"{self.student.username} — {self.sequence.name} : {self.position}"


class StudentSessionPlan(models.Model):
    """Store one student's place in a sequence's sessions and waiting state."""

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="session_plan",
        verbose_name="Élève",
    )
    session = models.ForeignKey(
        Session,
        on_delete=models.CASCADE,
        related_name="student_plans",
        verbose_name="Séance",
    )
    position = models.PositiveIntegerField(default=0, verbose_name="Rang")
    is_postponed = models.BooleanField(default=False, verbose_name="En attente")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["student", "session"], name="unique_student_session_plan"
            )
        ]
        verbose_name = "Place de séance"
        verbose_name_plural = "Places de séance"

    def __str__(self):
        return f"{self.student.username} — {self.session.name} : {self.position}"