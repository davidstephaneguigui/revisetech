"""Project-specific password validators for student accounts."""
from django.core.exceptions import ValidationError

MINIMUM_DIGITS = 2


class TwoDigitsValidator:
    """Require at least two digits in the password."""

    def validate(self, password, user=None):
        if sum(char.isdigit() for char in password) < MINIMUM_DIGITS:
            raise ValidationError(
                "Le mot de passe doit contenir au moins deux chiffres.",
                code="password_too_few_digits",
            )

    def get_help_text(self):
        return "Votre mot de passe doit contenir au moins deux chiffres."


class UppercaseValidator:
    """Require at least one uppercase letter in the password."""

    def validate(self, password, user=None):
        if not any(char.isupper() for char in password):
            raise ValidationError(
                "Le mot de passe doit contenir au moins une majuscule.",
                code="password_no_uppercase",
            )

    def get_help_text(self):
        return "Votre mot de passe doit contenir au moins une majuscule."