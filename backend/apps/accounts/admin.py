from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import AdminUserCreationForm
from django.contrib.auth.models import Group

from .decorators import ROLE_DEFAULTS, default_roles
from .models import StudentActivation, StudentInvitation, User


class RoleUserCreationForm(AdminUserCreationForm):
    """Account creation: one role, expanded into groups on save."""

    role = forms.ChoiceField(
        choices=[(name, name) for name in ROLE_DEFAULTS],
        label="Rôle",
        help_text="Les groupes de ce rôle seront attribués automatiquement.",
    )


class RevisetechUserAdmin(UserAdmin):
    add_form = RoleUserCreationForm
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "username",
                    "role",
                    "usable_password",
                    "password1",
                    "password2",
                ),
            },
        ),
    )

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        role = form.cleaned_data.get("role")
        if not role or change:
            return
        if role == "Administrateur":
            form.instance.is_staff = True
            form.instance.save(update_fields=["is_staff"])
        for name in default_roles(role):
            group, _ = Group.objects.get_or_create(name=name)
            form.instance.groups.add(group)


admin.site.register(User, RevisetechUserAdmin)


@admin.register(StudentActivation)
class StudentActivationAdmin(admin.ModelAdmin):
    list_display = ("student", "expires_at", "code_hash")
    search_fields = ("student__username",)
    list_select_related = ("student",)


@admin.register(StudentInvitation)
class StudentInvitationAdmin(admin.ModelAdmin):
    list_display = ("student", "email", "expires_at", "created_at")
    search_fields = ("student__username", "email")
    list_select_related = ("student",)