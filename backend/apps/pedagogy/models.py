import hashlib

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models

ALLOWED_ATTACHMENT_EXTENSIONS = [
    "pdf",
    "zip",
    "scorm",
    "h5p",
    "png",
    "jpg",
    "jpeg",
    "mp3",
    "wav",
    "ogg",
    "m4a",
    "mp4",
    "webm",
    "ogv",
]

class SequenceStatus(models.TextChoices):
    """The four lifecycle states of a sequence."""

    DRAFT = "DRAFT", "En cours"
    SUBMITTED = "SUBMITTED", "Soumise"
    VALIDATED = "VALIDATED", "Validée"
    ARCHIVED = "ARCHIVED", "Archivée"


class ArchiveReason(models.TextChoices):
    """Archive reason of a sequence."""

    REJETEE = "REJETEE", "Rejetée"
    ABANDONNEE = "ABANDONNEE", "Abandonnée"
    AUTO = "AUTO", "Archivage automatique"


class Matiere(models.Model):
    name = models.CharField(max_length=100, verbose_name="Nom de la matière")
    color_hex = models.CharField(max_length=7, default="#333333", verbose_name="Couleur (hex)")
    credits_total = models.PositiveSmallIntegerField(
        default=10,
        verbose_name="Crédits de la matière",
        help_text="Nombre total de crédits visés pour cette matière (10 par défaut).",
    )
    creator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_subjects",
        verbose_name="Concepteur",
    )
    
    class Meta:
        verbose_name = "Matière"
        verbose_name_plural = "Matières"

    def __str__(self):
        return self.name


class Chapter(models.Model):
    name = models.CharField(max_length=200, verbose_name="Nom du chapitre/module")
    matiere = models.ForeignKey(Matiere, on_delete=models.CASCADE, related_name="chapters", verbose_name="Matière")
    
    class Meta:
        verbose_name = "Chapitre / Module"
        verbose_name_plural = "Chapitres / Modules"

    def __str__(self):
        return f"{self.matiere.name} - {self.name}"


class Sequence(models.Model):
    name = models.CharField(max_length=200, verbose_name="Nom de la séquence")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Date de création")
    # Field introduced to index the sequence 
    tags = models.CharField(max_length=255, blank=True, help_text="Mots-clés séparés par des virgules (ex: binaire, logique, SIN)")
    #  Fields for the "Intention" phase
    objectives = models.TextField(blank=True, null=True, verbose_name="Objectifs de la séquence")
    modalities = models.TextField(blank=True, null=True, verbose_name="Modalités et place dans la progression")
    program_rank = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name="Rang au programme",
        help_text="Ordre par défaut de la séquence dans le programme, défini par le régulateur.",
    )
    credits = models.PositiveSmallIntegerField(
        default=1,
        verbose_name="Crédits de la séquence",
    )
    points = models.PositiveSmallIntegerField(
        default=100,
        verbose_name="Points de la séquence",
        help_text="Barème de points de la séquence, par exemple 50 ou 100.",
    )
    challenge_level3_points = models.PositiveSmallIntegerField(
        default=3,
        choices=[(3, "3 points"), (4, "4 points"), (5, "5 points")],
        verbose_name="Points d'un défi 3 étoiles",
        help_text="Points rapportés par un défi de niveau 3 dans cette séquence.",
    )
    # Other fields concerning the Sequence
    status = models.CharField(
        max_length=20,
        choices=SequenceStatus.choices,
        default=SequenceStatus.DRAFT,
        verbose_name="Statut",
    )
    chapter = models.ForeignKey(Chapter, on_delete=models.CASCADE, related_name="sequences", verbose_name="Chapitre")
    creator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, related_name="created_sequences", verbose_name="Concepteur", null=True, blank=True)
    regulator_comment = models.TextField(blank=True, null=True, verbose_name="Commentaire du régulateur")
    needs_second_review = models.BooleanField(default=False, verbose_name="Nécessite une seconde validation")
    first_regulator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='first_reviews', verbose_name="Premier régulateur ayant validé")
    has_unreviewed_changes = models.BooleanField(default=False, verbose_name="Modifications non validées")

    # Cycle de vie (lot 1)
    submitted_at = models.DateTimeField(null=True, blank=True, verbose_name="Soumise le")
    validated_at = models.DateTimeField(null=True, blank=True, verbose_name="Validée le")
    archived_at = models.DateTimeField(null=True, blank=True, verbose_name="Archivée le")
    archive_reason = models.CharField(
        max_length=20,
        choices=ArchiveReason.choices,
        blank=True,
        default="",
        verbose_name="Motif d'archivage",
    )
    parent_sequence = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="variants",
        verbose_name="Séquence d'origine",
    )
    variant_comment = models.TextField(blank=True, default="", verbose_name="Commentaire de variante")

    class Meta:
        verbose_name = "Séquence"
        verbose_name_plural = "Séquences"

    def __str__(self):
        return self.name


class PlannedSession(models.Model):
    SESSION_TYPES = [
        ('COURSE', 'Cours'),
        ('TD', 'Travaux Dirigés'),
        ('TP', 'Travaux Pratiques'),
        ('PROJECT', 'Projet'),
    ]

    sequence = models.ForeignKey(Sequence, on_delete=models.CASCADE, related_name="planned_sessions", verbose_name="Séquence")
    order = models.IntegerField(default=1, verbose_name="Numéro")
    name = models.CharField(max_length=200, verbose_name="Titre de la séance")
    objective = models.TextField(verbose_name="Objectif de la séance", blank=True)
    session_type = models.CharField(max_length=20, choices=SESSION_TYPES, default='COURSE', verbose_name="Type de séance")
    is_movable = models.BooleanField(
        default=True,
        verbose_name="Séance déplaçable",
        help_text="Si décoché, l'élève ne peut pas déplacer cette séance.",
    )
    is_postponable = models.BooleanField(
        default=True,
        verbose_name="Séance reportable",
        help_text="Si décoché, l'élève ne peut pas mettre cette séance en attente.",
    )

    class Meta:
        verbose_name = "Séance prévisionnelle"
        verbose_name_plural = "Séances prévisionnelles"
        ordering = ['order']
        constraints = [
            models.UniqueConstraint(fields=['sequence', 'order'], name='unique_planned_session_order_per_sequence')
        ]

    def __str__(self):
        return f"Séance {self.order} : {self.name}"


class Session(models.Model):
    SESSION_TYPES = [
        ('COURSE', 'Cours'),
        ('TD', 'Travaux Dirigés'),
        ('TP', 'Travaux Pratiques'),
        ('PROJECT', 'Projet'),
    ]

    sequence = models.ForeignKey(Sequence, on_delete=models.CASCADE, related_name="sessions", verbose_name="Séquence")
    order = models.IntegerField(default=1, verbose_name="Numéro de la séance")
    name = models.CharField(max_length=200, verbose_name="Titre de la séance")
    objective = models.TextField(verbose_name="Objectif de la séance", blank=True)
    session_type = models.CharField(max_length=20, choices=SESSION_TYPES, default='COURSE', verbose_name="Type de séance")
    is_essential = models.BooleanField(default=True, verbose_name="Séance essentielle", help_text="Si décoché, la séance est considérée comme facultative pour l'enseignant.")
    is_movable = models.BooleanField(
        default=True,
        verbose_name="Séance déplaçable",
        help_text="Si décoché, l'élève ne peut pas déplacer cette séance.",
    )
    is_postponable = models.BooleanField(
        default=True,
        verbose_name="Séance reportable",
        help_text="Si décoché, l'élève ne peut pas mettre cette séance en attente.",
    )

    # Selective validation (batch 1)
    is_validated = models.BooleanField(default=False, verbose_name="Séance validée")
    validated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="validated_sessions",
        verbose_name="Validée par",
    )
    validated_at = models.DateTimeField(null=True, blank=True, verbose_name="Validée le")
    
    class Meta:
        verbose_name = "Séance"
        verbose_name_plural = "Séances"
        ordering = ['order']
        constraints = [
            models.UniqueConstraint(fields=['sequence', 'order'], name='unique_session_order_per_sequence')
        ]

    def __str__(self):
        return f"Séance {self.order} : {self.name}"


class ChallengeDifficulty(models.IntegerChoices):
    """The three-star scale of a challenge."""

    DISCOVERY = 1, "Une étoile — découverte"
    COURSE = 2, "Deux étoiles — dans le périmètre du cours"
    CLOSING = 3, "Trois étoiles — clôture de séquence"


class ActivityNature(models.TextChoices):
    """Whether an activity teaches or practises."""

    LEARNING = "LEARNING", "Apprentissage"
    PRACTICE = "PRACTICE", "Pratique"


class Activity(models.Model):
    ACTIVITY_TYPES = [
        ('COURSE', 'Cours'),
        ('TP', 'Travaux Pratiques'),
        ('EXERCISE', 'Exercice'),
        ('QUIZ', 'Quiz'),
        ('WHITEBOARD', 'Tableau blanc'),
    ]
    
    title = models.CharField(max_length=200, verbose_name="Titre de l'activité")
    activity_type = models.CharField(max_length=20, choices=ACTIVITY_TYPES, verbose_name="Type d'activité")
    nature = models.CharField(
        max_length=20,
        choices=ActivityNature.choices,
        default=ActivityNature.LEARNING,
        verbose_name="Nature de l'activité",
        help_text="Apprentissage (cours) ou pratique (exercice, quiz, TP).",
    )
    modalities = models.TextField(
        blank=True,
        verbose_name="Modalités de mise en œuvre",
        help_text="Matériel nécessaire, organisation et conditions de mise en œuvre.",
    )
    context = models.TextField(
        blank=True,
        verbose_name="Contexte de l'activité",
        help_text="Très courte phrase pour contextualiser l'exercice ou le quiz.",
    )
    pages = models.JSONField(
        default=list,
        blank=True,
        verbose_name="Pages de cours",
        help_text="Pages structurées d'une activité de cours (titres, paragraphes, encadrés).",
    )
    is_challenge = models.BooleanField(
        default=False,
        verbose_name="Défi",
        help_text="Un défi s'affiche dans la rubrique des défis, pas dans le classeur.",
    )
    difficulty = models.PositiveSmallIntegerField(
        choices=ChallengeDifficulty.choices,
        null=True,
        blank=True,
        verbose_name="Difficulté du défi",
    )
    objective = models.TextField(blank=True, verbose_name="Objectif du défi")
    sessions = models.ManyToManyField(
        Session,
        through="SessionActivity",
        related_name="activities",
        blank=True,
        verbose_name="Séances associées",
    )
    
    content = models.TextField(blank=True, null=True, verbose_name="Contenu textuel (Cours, consignes)")
    external_url = models.URLField(blank=True, null=True, verbose_name="Lien externe (Vidéo, simulateur...)")
    file_upload = models.FileField(
        upload_to='activities/',
        blank=True,
        null=True,
        verbose_name="Fichier joint (SCORM, H5P, PDF...)",
        validators=[
            FileExtensionValidator(
                ALLOWED_ATTACHMENT_EXTENSIONS,
                message=(
                    "Ce type de fichier n'est pas accepté. "
                    "Formats autorisés : PDF, ZIP, SCORM, H5P, PNG, JPEG, "
                    "MP3, WAV, OGG, M4A, MP4, WEBM ou OGV."
                ),
            )
        ],
    )

    is_local = models.BooleanField(default=False, verbose_name="Activité locale", help_text="Si coché, cette activité n'apparaît que pour la classe spécifiée.")
    creator = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_activities',
        verbose_name="Créateur",
    )
    cloned_from = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='clones',
        verbose_name="Clonée depuis",
    )
    classe = models.ForeignKey('classroom.Classe', on_delete=models.CASCADE, null=True, blank=True, related_name='local_activities', verbose_name="Classe concernée (si local)")
    
    class Meta:
        verbose_name = "Activité"
        verbose_name_plural = "Activités"

    def __str__(self):
        return f"{self.title} ({self.get_activity_type_display()})"

    @property
    def type_badge_class(self):
        """Colour family of the activity type: violet or blue."""
        if self.nature == "PRACTICE":
            return "badge-type-practice"
        return "badge-type-learning"

    @property
    def type_badge_color(self):
        """Stable shade in the nature colour family, including future types."""
        code = str(self.activity_type or "")
        known_types = {
            "COURSE": 0,
            "TP": 1,
            "EXERCISE": 2,
            "QUIZ": 3,
            "WHITEBOARD": 4,
        }
        if code in known_types:
            seed = known_types[code]
            hue_offset = seed * 6
            lightness = 32 + (seed * 2) % 8
            saturation = 62 + (seed * 3) % 12
        else:
            digest = hashlib.sha1(code.encode("utf-8")).digest()
            hue_offset = digest[0] % 30
            lightness = 30 + digest[1] % 10
            saturation = 58 + digest[2] % 16
        if self.nature == "PRACTICE":
            hue = 200 + hue_offset
        else:
            hue = 270 + hue_offset
        return f"hsl({hue}, {saturation}%, {lightness}%)"

    @property
    def type_badge_style(self):
        """Inline style of the activity type badge shade."""
        return f"background-color: {self.type_badge_color}; color: #fff;"

    @property
    def nature_badge_class(self):
        """CSS class that distinguishes learning from practice."""
        if self.nature == "PRACTICE":
            return "badge-nature-practice"
        return "badge-nature-learning"

    def clean(self):
        """Validate the challenge difficulty and the local/class relation."""
        super().clean()
        if self.is_challenge and self.difficulty is None:
            raise ValidationError({"difficulty": "Choisissez la difficulté du défi."})
        if not self.is_challenge:
            self.difficulty = None
        if self.is_local and self.classe_id is None:
            raise ValidationError(
                {"classe": "Une activité locale doit être rattachée à une classe."}
            )
        if not self.is_local and self.classe_id is not None:
            raise ValidationError(
                {
                    "classe": (
                        "Une activité partagée ne doit pas être rattachée à une "
                        "classe."
                    )
                }
            )


class SessionActivity(models.Model):
    """Link between a session and an activity, with its validation.

    An activity can belong to several sessions: validating an activity is therefore decided session by session, not on the activity itself.
    """

    session = models.ForeignKey(
        Session,
        on_delete=models.CASCADE,
        related_name="session_activities",
        verbose_name="Séance",
    )
    activity = models.ForeignKey(
        Activity,
        on_delete=models.CASCADE,
        related_name="session_activities",
        verbose_name="Activité",
    )
    order = models.PositiveIntegerField(default=1, verbose_name="Ordre dans la séance")
    is_movable = models.BooleanField(
        default=True,
        verbose_name="Activité déplaçable",
        help_text="Si décoché, l'élève ne peut pas déplacer cette activité.",
    )
    is_postponable = models.BooleanField(
        default=True,
        verbose_name="Activité reportable",
        help_text="Si décoché, l'élève ne peut pas mettre cette activité en attente.",
    )
    is_deletable = models.BooleanField(
        default=True,
        verbose_name="Activité supprimable",
        help_text="Si décoché, le concepteur ne peut pas retirer cette activité de la séance.",
    )
    is_validated = models.BooleanField(default=False, verbose_name="Activité validée")
    validated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="validated_session_activities",
        verbose_name="Validée par",
    )
    validated_at = models.DateTimeField(null=True, blank=True, verbose_name="Validée le")

    class Meta:
        verbose_name = "Activité de séance"
        verbose_name_plural = "Activités de séance"
        ordering = ["order", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "activity"],
                name="unique_activity_per_session",
            )
        ]

    def __str__(self):
        return f"{self.session} — {self.activity}"


class SessionPhase(models.Model):
    """Store an ordered teaching phase and its optional activity."""

    session = models.ForeignKey(
        Session,
        on_delete=models.CASCADE,
        related_name="phases",
    )
    order = models.PositiveIntegerField()
    name = models.CharField(max_length=200)
    duration_minutes = models.PositiveIntegerField(null=True, blank=True)
    objective = models.TextField(blank=True)
    instructions = models.TextField()
    activity = models.ForeignKey(
        Activity,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="session_phases",
    )

    class Meta:
        ordering = ["order"]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "order"],
                name="unique_session_phase_order",
            ),
        ]

    def __str__(self):
        return f"{self.session} — {self.order}. {self.name}"


class QuestionType(models.TextChoices):
    """Question type for the quiz player."""

    CHOICE = "CHOICE", "Choix multiple"
    WRITTEN = "WRITTEN", "Réponse écrite"
    ORDER_WORDS = "ORDER_WORDS", "Mots dans l'ordre"
    FILL_BLANK = "FILL_BLANK", "Texte à trous"
    POSITION_SLOTS = "POSITION_SLOTS", "Positions réservées"


class Question(models.Model):
    activity = models.ForeignKey(
        Activity,
        on_delete=models.CASCADE,
        related_name="questions",
        limit_choices_to={"activity_type__in": ["QUIZ", "EXERCISE"]},
        verbose_name="Activité (Quiz ou exercice)",
    )
    text = models.TextField(verbose_name="Question")
    order = models.IntegerField(default=1, verbose_name="Ordre d'apparition")
    question_type = models.CharField(
        max_length=20,
        choices=QuestionType.choices,
        default=QuestionType.CHOICE,
        verbose_name="Type de question",
    )
    expected_answer = models.TextField(
        blank=True,
        verbose_name="Réponse attendue",
        help_text="Sert au modèle pour noter une réponse écrite.",
    )
    keywords = models.CharField(
        max_length=255,
        blank=True,
        verbose_name="Vocabulaire attendu",
        help_text="Mots-clés séparés par des virgules.",
    )
    notion = models.CharField(
        max_length=200,
        blank=True,
        verbose_name="Notion évaluée",
        help_text="Notion courte utilisée dans le bilan, par exemple « Conversion décimal → binaire ».",
    )
    correction = models.TextField(
        blank=True,
        verbose_name="Phrase de correction",
        help_text="Courte phrase expliquant la bonne réponse en cas d'erreur ou de question passée.",
    )
    payload = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="Données de la question",
        help_text="Données propres au type de question.",
    )

    class Meta:
        verbose_name = "Question"
        verbose_name_plural = "Questions"
        ordering = ['order']

    def __str__(self):
        return f"{self.activity.title} - Q{self.order}"

    def clean(self):
        super().clean()
        if self.question_type == QuestionType.WRITTEN and not (
            self.expected_answer or ""
        ).strip():
            raise ValidationError(
                {"expected_answer": "Indiquez la réponse attendue."}
            )    


class Choice(models.Model):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="choices", verbose_name="Question")
    text = models.CharField(max_length=255, verbose_name="Texte du choix")
    is_correct = models.BooleanField(default=False, verbose_name="Est la bonne réponse ?")

    class Meta:
        verbose_name = "Choix de réponse"
        verbose_name_plural = "Choix de réponses"

    def __str__(self):
        return self.text