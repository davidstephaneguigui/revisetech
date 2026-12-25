from django.contrib import messages
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from ..activation import activate_student_account
from ..activation_forms import StudentActivationForm

ACTIVATION_FAILURE_LIMIT = 5
ACTIVATION_LOCKOUT_SECONDS = 30 * 60


def _client_ip(request):
    return request.META.get("REMOTE_ADDR", "unknown")


def _pair_key(request, username):
    return f"activation-failures:pair:{_client_ip(request)}:{username.casefold()}"


def _ip_key(request):
    return f"activation-failures:ip:{_client_ip(request)}"


def _activation_locked(request, username):
    return any(
        (cache.get(key) or 0) >= ACTIVATION_FAILURE_LIMIT
        for key in (_pair_key(request, username), _ip_key(request))
    )


def _record_activation_failure(request, username):
    for key in (_pair_key(request, username), _ip_key(request)):
        cache.set(
            key,
            (cache.get(key) or 0) + 1,
            timeout=ACTIVATION_LOCKOUT_SECONDS,
        )


def _clear_activation_failures(request, username):
    cache.delete(_pair_key(request, username))


@sensitive_post_parameters("code", "password1", "password2")
@never_cache
@require_http_methods(["GET", "POST"])
def student_first_login(request):
    """Display the activation form and redirect to login after activation."""
    form = StudentActivationForm(
        request.POST if request.method == "POST" else None
    )

    if request.method == "POST":
        username = (request.POST.get("username") or "").strip()
        if _activation_locked(request, username):
            form.add_error(
                None,
                "Trop de tentatives. Réessaie dans quelques minutes.",
            )
        elif form.is_valid():
            data = form.cleaned_data
            if data["password1"] != data["password2"]:
                form.add_error(
                    "password2",
                    "Les deux mots de passe doivent être identiques.",
                )
                _record_activation_failure(request, data["username"])
            else:
                try:
                    activate_student_account(
                        username=data["username"],
                        code=data["code"],
                        new_password=data["password1"],
                    )
                except ValidationError as error:
                    form.add_error(None, error)
                    _record_activation_failure(request, data["username"])
                else:
                    _clear_activation_failures(request, data["username"])
                    messages.success(
                        request,
                        "Ton compte est activé. Tu peux maintenant te connecter.",
                    )
                    return redirect("login")

    return render(request, "accounts/student_first_login.html", {"form": form})