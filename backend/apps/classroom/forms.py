from django import forms

from apps.pedagogy.models import Activity, Sequence, Session

from .models import Classe, Suggestion
from .utils import get_class_suggestable_sessions


class ClasseForm(forms.ModelForm):
    class Meta:
        model = Classe
        fields = ['name', 'level', 'specialty']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex: Groupe A'}),
            'level': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex: Première'}),
            'specialty': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex: STI2D'}),
        }
        labels = {
            'name': 'Nom de la classe',
            'level': 'Niveau',
            'specialty': 'Spécialité',
        }


class LocalActivityForm(forms.ModelForm):
    class Meta:
        model = Activity
        fields = ['title', 'activity_type', 'content', 'external_url', 'file_upload']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Titre de l\'activité'}),
            'activity_type': forms.Select(attrs={'class': 'form-select'}),
            'content': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Contenu de l\'activité (texte, consignes...)'}),
            'external_url': forms.URLInput(attrs={
                'class': 'form-control',
                'placeholder': 'https://... (vidéo, simulateur, tableau blanc...)',
            }),
            'file_upload': forms.FileInput(attrs={
                'class': 'form-control',
                'accept': '.pdf,.zip,.scorm,.h5p,.png,.jpg,.jpeg,.mp3,.wav,.ogg,.m4a,.mp4,.webm,.ogv',
            }),
        }
        labels = {
            'external_url': 'Lien externe (vidéo, simulateur, tableau blanc...)',
            'file_upload': 'Fichier joint (H5P, SCORM, PDF, audio, vidéo...)',
        }


class AddStudentForm(forms.Form):
    first_name = forms.CharField(
        max_length=150,
        label="Prénom",
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex: Jean'}),
    )
    last_name = forms.CharField(
        max_length=150,
        label="Nom",
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex: Dupont'}),
    )
    email = forms.EmailField(
        label="Adresse e-mail",
        widget=forms.EmailInput(
            attrs={
                'class': 'form-control',
                'placeholder': 'Ex: jean.dupont@example.org',
            }
        ),
        help_text=(
            "L’élève recevra un lien pour confirmer son adresse et choisir "
            "son mot de passe."
        ),
    )


class JoinClassForm(forms.Form):
    code_invitation = forms.CharField(
        max_length=20, 
        label="Code d'invitation",
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex: A1B2C3D4'})
    )


class SuggestionSessionChoiceField(forms.ModelChoiceField):
    """Display the session with its sequence, so numbers are unambiguous."""

    def label_from_instance(self, session):
        return f"{session.sequence.name} — Séance {session.order} : {session.name}"


class SuggestionForm(forms.ModelForm):
    session = SuggestionSessionChoiceField(
        queryset=Session.objects.none(),
        required=False,
        label="Séance à suggérer",
        widget=forms.Select(attrs={'class': 'form-select'}),
    )


    class Meta:
        model = Suggestion
        fields = ['activity', 'session', 'message']
        widgets = {
            'activity': forms.Select(attrs={'class': 'form-select'}),
            'message': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Ex: Révise bien ce chapitre avant le prochain contrôle.'}),
        }
        labels = {
            'activity': 'Activité à suggérer (facultatif)',
            'message': 'Message (optionnel)',
        }

    def clean(self):
        cleaned = super().clean()
        if self.errors:
            return cleaned
        activity = cleaned.get('activity')
        session = cleaned.get('session')
        if bool(activity) == bool(session):
            raise forms.ValidationError(
                "Choisissez une activité ou une séance, et une seule."
            )
        return cleaned


class ClassSuggestionForm(forms.ModelForm):
    activity = forms.ModelChoiceField(
        queryset=Activity.objects.none(),
        required=False,
        label="Activité à suggérer",
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    session = SuggestionSessionChoiceField(
        queryset=Session.objects.none(),
        required=False,
        label="Séance à suggérer",
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    class Meta:
        model = Suggestion
        fields = ['activity', 'session', 'message']
        widgets = {
            'message': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Ex: Revois cette activité avant le contrôle.'}),
        }
        labels = {
            'message': 'Message (optionnel)',
        }

    def clean(self):
        cleaned = super().clean()
        if self.errors:
            return cleaned
        activity = cleaned.get('activity')
        session = cleaned.get('session')
        if bool(activity) == bool(session):
            raise forms.ValidationError(
                "Choisissez une activité ou une séance, et une seule."
            )
        return cleaned


class SequenceSuggestionForm(forms.Form):
    """Suggest one session of a sequence to a whole class."""

    classe = forms.ModelChoiceField(
        queryset=Classe.objects.none(),
        label="Classe",
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    session = SuggestionSessionChoiceField(
        queryset=Session.objects.none(),
        label="Séance à suggérer",
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    message = forms.CharField(
        required=False,
        label="Message (optionnel)",
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Ex: Revois cette séance avant le contrôle.',
        }),
    )

    def clean(self):
        cleaned = super().clean()
        classe = cleaned.get('classe')
        session = cleaned.get('session')
        if classe and session:
            allowed = get_class_suggestable_sessions(classe).filter(
                pk=session.pk
            )
            if not allowed.exists():
                raise forms.ValidationError(
                    "Cette séance ne peut pas être suggérée à cette classe."
                )
        return cleaned


class AddSequenceToClassForm(forms.Form):
    sequences = forms.ModelMultipleChoiceField(
        queryset=Sequence.objects.none(), # We'll populate this in the view
        label="Choisir les séquences",
        widget=forms.SelectMultiple(attrs={'class': 'form-select', 'size': '10'})
    )


class ImportStudentsCSVForm(forms.Form):
    csv_file = forms.FileField(
        label="Fichier CSV",
        help_text="Le fichier doit contenir une colonne 'username' (et optionnellement 'first_name', 'last_name')."
    )