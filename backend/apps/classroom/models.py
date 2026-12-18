import uuid

from django.conf import settings
from django.db import models

from apps.pedagogy.models import Activity, Session


class Classe(models.Model):
    name = models.CharField(max_length=100, verbose_name="Nom de la classe")
    level = models.CharField(max_length=50, verbose_name="Niveau (ex: Première)")
    specialty = models.CharField(max_length=50, verbose_name="Spécialité (ex: STI2D)")
    code_invitation = models.CharField(max_length=20, unique=True, blank=True, null=True, verbose_name="Code d'invitation")
    main_teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.CASCADE, 
        related_name="main_classes", 
        verbose_name="Professeur principal"
    )
    students = models.ManyToManyField(
        settings.AUTH_USER_MODEL, 
        related_name="student_classes", 
        blank=True, 
        verbose_name="Élèves"
    )
    sequences = models.ManyToManyField(
        'pedagogy.Sequence', 
        related_name="classes", 
        blank=True, 
        verbose_name="Séquences au programme"
    )
    locked_sequences = models.ManyToManyField(
        'pedagogy.Sequence',
        related_name="progression_locked_classes",
        blank=True,
        verbose_name="Séquences à progression verrouillée",
    )
    
    def save(self, *args, **kwargs):
        if not self.code_invitation:
            # Generate a short, unique code (8 characters)
            self.code_invitation = str(uuid.uuid4())[:8].upper()
        super().save(*args, **kwargs)

    class Meta:
        verbose_name = "Classe"
        verbose_name_plural = "Classes"

    def __str__(self):
        return f"{self.name} ({self.level} {self.specialty})"


class SessionCompletion(models.Model):
    classe = models.ForeignKey('Classe', on_delete=models.CASCADE, related_name='completed_sessions')
    session = models.ForeignKey(Session, on_delete=models.CASCADE, related_name='completions')
    is_included = models.BooleanField(default=True, verbose_name="Séance incluse")
    is_locked = models.BooleanField(
        default=False,
        verbose_name="Progression verrouillée",
    )
    is_completed = models.BooleanField(default=False, verbose_name="Séance réalisée")
    prepared_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Préparée le",
    )
    updated_at = models.DateTimeField(auto_now=True)
    order =  models.PositiveIntegerField(default=0, verbose_name="Ordre personnalisé")

    class Meta:
        unique_together = ('classe', 'session')
        verbose_name = "Suivi de réalisation"
        verbose_name_plural = "Suivis de réalisation"

    def __str__(self):
        return f"{self.classe.name} - {self.session.name} : {'Fait' if self.is_completed else 'Non fait'}"


class ActivitySelection(models.Model):
    classe = models.ForeignKey(Classe, on_delete=models.CASCADE, related_name='selected_activities')
    activity = models.ForeignKey('pedagogy.Activity', on_delete=models.CASCADE, related_name='selections')
    is_used = models.BooleanField(default=True, verbose_name="Activité utilisée")
    order = models.PositiveIntegerField(default=0, verbose_name="Ordre personnalisé")

    class Meta:
        unique_together = ('classe', 'activity')
        verbose_name = "Sélection d'activité"
        verbose_name_plural = "Sélections d'activités"

    def __str__(self):
        return f"{self.classe.name} - {self.activity.title} : {'Oui' if self.is_used else 'Non'}"


class Suggestion(models.Model):
    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sent_suggestions", verbose_name="Enseignant")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name="received_suggestions", verbose_name="Élève")
    classe = models.ForeignKey(Classe, on_delete=models.CASCADE, null=True, blank=True, related_name="suggestions", verbose_name="Classe")
    activity = models.ForeignKey(Activity, on_delete=models.CASCADE, null=True, blank=True, verbose_name="Activité suggérée")
    session = models.ForeignKey('pedagogy.Session', on_delete=models.CASCADE, null=True, blank=True, verbose_name="Séance suggérée")
    message = models.TextField(blank=True, null=True, verbose_name="Message personnalisé")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Date de création")

    class Meta:
        verbose_name = "Suggestion"
        verbose_name_plural = "Suggestions"
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(activity__isnull=False, session__isnull=True)
                    | models.Q(activity__isnull=True, session__isnull=False)
                ),
                name="suggestion_single_target",
                violation_error_message="Une suggestion vise une activité ou une séance, pas les deux.",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(student__isnull=False, classe__isnull=True)
                    | models.Q(student__isnull=True, classe__isnull=False)
                ),
                name="suggestion_single_audience",
                violation_error_message="Une suggestion vise un élève ou une classe, pas les deux.",
            ),
        ]

    def __str__(self):
        audience = self.student or self.classe
        return f"Suggestion pour {audience} - {self.target_title}"

    @property
    def target_title(self):
        """Titre de la cible : l'activité, ou la séance numérotée."""
        if self.activity_id:
            return self.activity.title
        return f"Séance {self.session.order} : {self.session.name}"


class SuggestionRead(models.Model):
    suggestion = models.ForeignKey(Suggestion, on_delete=models.CASCADE, related_name="reads", verbose_name="Suggestion")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="read_suggestions", verbose_name="Élève")
    read_at = models.DateTimeField(auto_now_add=True, verbose_name="Lue le")
    is_cleared = models.BooleanField(
        default=False, verbose_name="Effacée par l'élève"
    )

    class Meta:
        verbose_name = "Lecture de suggestion"
        verbose_name_plural = "Lectures de suggestion"
        constraints = [
            models.UniqueConstraint(fields=["suggestion", "student"], name="suggestion_read_once"),
        ]

    def __str__(self):
        return f"{self.student.username} - {self.suggestion.target_title}"