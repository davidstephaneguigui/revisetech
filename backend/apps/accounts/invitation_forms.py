from django.contrib.auth.forms import SetPasswordForm


class StudentInvitationPasswordForm(SetPasswordForm):
    """Choose the first password of an invited student account."""

    def __init__(self, user, *args, **kwargs):
        super().__init__(user, *args, **kwargs)
        self.fields["new_password1"].label = "Nouveau mot de passe"
        self.fields["new_password2"].label = "Confirmer le mot de passe"
        for field in (self.fields["new_password1"], self.fields["new_password2"]):
            field.widget.attrs.update(
                {
                    "class": "form-control",
                    "autocomplete": "new-password",
                }
            )