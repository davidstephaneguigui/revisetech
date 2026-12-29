from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from ..invitation_forms import StudentInvitationPasswordForm
from ..invitations import activate_invited_student, invitation_is_valid
from ..models import StudentInvitation


@sensitive_post_parameters("new_password1", "new_password2")
@never_cache
@require_http_methods(["GET", "POST"])
def student_invitation(request, student_id, token):
    """Confirm an e-mail invitation and let the student choose a password."""
    User = get_user_model()
    student = User.objects.filter(pk=student_id).first()
    invitation = (
        StudentInvitation.objects.filter(student=student).first()
        if student is not None
        else None
    )
    if (
        student is None
        or student.is_active
        or student.has_usable_password()
        or not invitation_is_valid(invitation, token)
    ):
        return render(
            request,
            "accounts/student_invitation.html",
            {"invalid": True},
        )

    form = StudentInvitationPasswordForm(
        student,
        request.POST if request.method == "POST" else None,
    )
    if request.method == "POST" and form.is_valid():
        try:
            activate_invited_student(
                student.pk,
                token,
                form.cleaned_data["new_password1"],
            )
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(
                request,
                "Ton compte est activé. Tu peux maintenant te connecter.",
            )
            return redirect("login")

    return render(
        request,
        "accounts/student_invitation.html",
        {"student": student, "form": form},
    )