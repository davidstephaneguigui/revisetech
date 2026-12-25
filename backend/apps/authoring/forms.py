from django import forms

from apps.authoring.documents import read_editable_document
from apps.authoring.importing import validate_plan
from apps.pedagogy.models import (
    Activity,
    ActivityNature,
    Chapter,
    Choice,
    PlannedSession,
    Question,
    QuestionType,
    Sequence,
    Session,
)


class SequenceIntentionForm(forms.ModelForm):
    class Meta:
        model = Sequence
        fields = [
            'tags',
            'objectives',
            'modalities',
            'credits',
            'points',
            'challenge_level3_points',
        ]
        widgets = {
            'tags': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex: binaire, logique, SIN, Arduino'}),
            'objectives': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Objectifs pédagogiques de la séquence...'}),
            'modalities': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Place dans la progression, prérequis...'}),
            'credits': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
            'points': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
            'challenge_level3_points': forms.Select(attrs={'class': 'form-select'}),
        }
        labels = {
            'tags': 'Mots-clés (Tags)',
            'objectives': 'Objectifs de la séquence',
            'modalities': 'Modalités et place dans la progression',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Make all fields required
        self.fields['tags'].required = True
        self.fields['objectives'].required = True
        self.fields['modalities'].required = True


class SequenceForm(forms.ModelForm):
    class Meta:
        model = Sequence
        fields = ['name', 'chapter']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex: Numération'}),
            'chapter': forms.Select(attrs={'class': 'form-select'}),
        }
        labels = {
            'name': 'Nom de la séquence',
            'chapter': 'Chapitre parent',
        }


class ImportJSONField(forms.JSONField):
    """Render an empty JSON input without displaying null."""

    def prepare_value(self, value):
        if value is None:
            return ""
        return super().prepare_value(value)


class EditableDocumentField(forms.FileField):
    """Upload an editable document and return its decoded text."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label", "Document modifiable")
        kwargs.setdefault(
            "help_text",
            "Fichier texte source (.docx, .pptx, .tex ou .xml). Les fichiers PDF ne sont pas acceptés.",
        )
        kwargs.setdefault(
            "widget",
            forms.ClearableFileInput(
                attrs={
                    "class": "form-control",
                    "accept": ".docx,.pptx,.tex,.xml",
                }
            ),
        )
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        upload = super().clean(data, initial)
        if not upload:
            return ""
        return read_editable_document(upload)


class SequenceImportForm(forms.Form):
    """Validate pasted sequence JSON and its destination chapter."""

    chapter = forms.ModelChoiceField(
        label="Chapitre de destination",
        queryset=Chapter.objects.order_by("name", "pk"),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    sequence_json = forms.JSONField(
        label="JSON de la séquence",
        widget=forms.Textarea(
            attrs={
                "class": "form-control font-monospace",
                "rows": 10,
                "placeholder": "Collez ici le code généré par votre IA.",
            }
        ),
        error_messages={
            "invalid": "Collez un JSON valide, sans les balises Markdown ```."
        },
    )

    def clean_sequence_json(self):
        """Check the parsed JSON against the sequence or full-sequence schema."""
        data = self.cleaned_data["sequence_json"]
        if isinstance(data, dict) and "sessions" in data:
            return validate_plan("sequence_full", data)
        return validate_plan("sequence", data)


class SequenceGenerationForm(forms.Form):
    """Generate a draft sequence from one editable document."""

    document = EditableDocumentField()
    chapter = forms.ModelChoiceField(
        label="Chapitre de destination",
        queryset=Chapter.objects.order_by("name", "pk"),
        widget=forms.Select(attrs={"class": "form-select"}),
    )


class SessionImportForm(forms.Form):
    """Validate pasted JSON for sessions in the current sequence."""

    sessions_json = ImportJSONField(
        label="JSON des séances",
        widget=forms.Textarea(
            attrs={
                "class": "form-control font-monospace",
                "rows": 10,
                "placeholder": "Collez ici le code généré par votre IA.",
            }
        ),
        error_messages={
            "invalid": "Collez un JSON valide, sans les balises Markdown ```."
        },
    )

    def clean_sessions_json(self):
        """Check the parsed JSON against the session import schema."""
        return validate_plan("sessions", self.cleaned_data["sessions_json"])


class SessionDetailImportForm(forms.Form):
    """Validate a session outline and its optional draft activities."""

    session_detail_json = ImportJSONField(
        label="JSON du déroulé de la séance",
        widget=forms.Textarea(
            attrs={
                "class": "form-control font-monospace",
                "rows": 10,
                "placeholder": "Collez ici votre contenu généré par l’IA.",
            }
        ),
        error_messages={
            "invalid": "Collez un JSON valide, sans les balises Markdown ```."
        },
    )

    def clean_session_detail_json(self):
        """Check the parsed outline against the session detail schema."""
        return validate_plan("session_detail", self.cleaned_data["session_detail_json"])


class SessionDetailGenerationForm(forms.Form):
    """Generate a session outline from one editable document."""

    document = EditableDocumentField()


class SessionsGenerationForm(forms.Form):
    """Generate several sessions from one editable document."""

    document = EditableDocumentField()


class ActivityGenerationForm(forms.Form):
    """Generate one activity from one editable document."""

    document = EditableDocumentField()


class ActivityImportForm(forms.Form):
    """Validate pasted activity JSON for the open session."""

    activity_json = ImportJSONField(
        label="JSON de l’activité",
        widget=forms.Textarea(
            attrs={
                "class": "form-control font-monospace",
                "rows": 10,
                "placeholder": "Collez ici le code généré par votre IA.",
            }
        ),
        error_messages={
            "invalid": "Collez un JSON valide, sans les balises Markdown ```."
        },
    )

    def clean_activity_json(self):
        """Check the parsed JSON against the published activity schema."""
        return validate_plan("activity", self.cleaned_data["activity_json"])


class PlannedSessionForm(forms.ModelForm):
    class Meta:
        model = PlannedSession
        fields = [
            'order', 'name', 'objective', 'session_type',
            'is_movable', 'is_postponable',
        ]
        widgets = {
            'order': forms.NumberInput(attrs={'class': 'form-control', 'style': 'width: 80px;'}),
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex: Découverte du binaire'}),
            'objective': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Objectif principal...'}),
            'session_type': forms.Select(attrs={'class': 'form-select'}),
            'is_movable': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_postponable': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
        labels = {
            'order': 'N°',
            'name': 'Titre',
            'objective': 'Objectif',
            'session_type': 'Type',
            'is_movable': 'Déplaçable',
            'is_postponable': 'Reportable',
        }


class SessionForm(forms.ModelForm):
    class Meta:
        model = Session
        fields = ['name', 'objective', 'is_movable', 'is_postponable']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex: Binaire vs décimal'}),
            'objective': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Objectif pédagogique de la séance...'}),
            'is_movable': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_postponable': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class SessionCreationForm(SessionForm):
    """Add an optional insertion position when creating a session."""

    position = forms.IntegerField(
        label="Rang dans la liste",
        min_value=1,
        required=False,
        help_text="Laissez vide pour ajouter la séance à la fin.",
        widget=forms.NumberInput(attrs={"class": "form-control"}),
    )
    

class ActivityForm(forms.ModelForm):
    nature = forms.ChoiceField(
        choices=ActivityNature.choices,
        required=False,
        initial=ActivityNature.LEARNING,
        label="Nature de l'activité",
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    class Meta:
        model = Activity
        fields = [
            'title', 'activity_type', 'nature', 'modalities', 'context',
            'is_challenge', 'difficulty', 'objective',
            'content', 'external_url', 'file_upload',
        ]
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex: Exercice de conversion'}),
            'activity_type': forms.Select(attrs={'class': 'form-select'}),
            'nature': forms.Select(attrs={'class': 'form-select'}),
            'modalities': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Matériel, organisation, conditions de mise en œuvre...',
            }),
            'context': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Très courte phrase de contexte...',
            }),
            'is_challenge': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'difficulty': forms.Select(attrs={'class': 'form-select'}),
            'objective': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Ce que l’élève doit savoir faire...',
            }),
            'content': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Contenu du cours ou consignes...'}),
            'external_url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://...'}),
            'file_upload': forms.FileInput(attrs={'class': 'form-control'}),
        }
        labels = {
            'title': 'Titre de l\'activité',
            'activity_type': 'Type d\'activité',
            'nature': 'Nature de l\'activité',
            'modalities': 'Modalités de mise en œuvre',
            'context': 'Contexte de l\'activité',
            'is_challenge': 'Défi',
            'difficulty': 'Difficulté du défi',
            'objective': 'Objectif du défi',
            'content': 'Contenu textuel',
            'external_url': 'Lien externe (optionnel)',
            'file_upload': 'Fichier joint (optionnel)',
        }

    def clean_nature(self):
        return self.cleaned_data.get('nature') or ActivityNature.LEARNING


class QuestionForm(forms.ModelForm):
    question_type = forms.ChoiceField(
        choices=QuestionType.choices,
        required=False,
        initial=QuestionType.CHOICE,
        label='Type',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    order_words = forms.CharField(
        required=False,
        label="Mots dans le bon ordre",
        help_text=(
            "Pour les questions « Mots dans l'ordre » : séparez les mots "
            "par des virgules, dans le bon ordre."
        ),
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "Les, mots, dans, le, bon, ordre",
            }
        ),
    )
    fill_answers = forms.CharField(
        required=False,
        label="Réponses des trous",
        help_text=(
            "Pour une question « Texte à trous » : écrivez ___ dans le texte "
            "à chaque trou, puis séparez les réponses par des barres "
            "verticales |, dans l'ordre."
        ),
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "chat | dort",
            }
        ),
    )
    position_slots = forms.CharField(
        required=False,
        label="Positions réservées",
        help_text=(
            "Pour une question « Positions réservées » (conversion, "
            "numération de position) : une position par ligne, au format "
            "étiquette | réponse, dans l'ordre des cases."
        ),
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 3,
                "placeholder": "128 | 1\n64 | 1\n32 | 0",
            }
        ),
    )

    
    def clean_question_type(self):
        return self.cleaned_data.get('question_type') or QuestionType.CHOICE

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound and self.instance and self.instance.pk:
            payload = self.instance.payload or {}
            if self.instance.question_type == "ORDER_WORDS":
                self.initial.setdefault(
                    "order_words", ", ".join(payload.get("words", []))
                )
            elif self.instance.question_type == "FILL_BLANK":
                self.initial.setdefault(
                    "fill_answers", " | ".join(payload.get("answers", []))
                )
            elif self.instance.question_type == "POSITION_SLOTS":
                self.initial.setdefault(
                    "position_slots",
                    "\n".join(
                        f"{position.get('label', '')} | {position.get('answer', '')}"
                        for position in payload.get("positions", [])
                    ),
                )

    class Meta:
        model = Question
        fields = [
            'text', 'question_type', 'expected_answer', 'keywords',
            'notion', 'correction', 'order',
        ]
        widgets = {
            'text': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Texte de la question'}),
            'expected_answer': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'keywords': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex: ET, sortie, table de vérité'}),
            'notion': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex: Conversion décimal → binaire'}),
            'correction': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': "Courte phrase de correction affichée à l'élève"}),
            'order': forms.NumberInput(attrs={'class': 'form-control', 'style': 'width: 80px;'}),
        }
        labels = {
            'text': 'Question',
            'expected_answer': 'Réponse attendue',
            'keywords': 'Vocabulaire attendu',
            'notion': 'Notion évaluée',
            'correction': 'Phrase de correction',
            'order': 'N°',
        }


class ChoiceForm(forms.ModelForm):
    class Meta:
        model = Choice
        fields = ['text', 'is_correct']
        widgets = {
            'text': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Texte du choix'}),
            'is_correct': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
        labels = {
            'text': 'Choix',
            'is_correct': 'Correct ?',
        }