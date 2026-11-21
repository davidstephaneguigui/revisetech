from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from ..activation import activate_student_account
from ..activation_forms import StudentActivationForm


@sensitive_post_parameters("code", "password1", "password2")
@never_cache
@require_http_methods(["GET", "POST"])
def student_first_login(request):
    """Display the activation form and redirect to login after activation."""
    form = StudentActivationForm(
        request.POST if request.method == "POST" else None
    )

    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        if data["password1"] != data["password2"]:
            form.add_error("password2", "Les deux mots de passe doivent être identiques.")
        else:
            try:
                activate_student_account(
                    username=data["username"],
                    code=data["code"],
                    new_password=data["password1"],
                )
            except ValidationError as error:
                form.add_error(None, error)
            else:
                messages.success(
                    request, "Ton compte est activé. Tu peux maintenant te connecter."
                )
                return redirect("login")

    return render(request, "accounts/student_first_login.html", {"form": form})