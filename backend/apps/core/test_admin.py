"""Admin registration checks: every project table must be visible."""

from django.apps import apps
from django.contrib import admin
from django.urls import reverse

from apps.testing import RevisetechTestCase

PROJECT_APPS = (
    "accounts",
    "authoring",
    "classroom",
    "core",
    "learning",
    "pedagogy",
    "regulation",
)


class AdminRegistrationTests(RevisetechTestCase):
    def test_every_project_model_is_registered(self):
        missing = [
            model.__name__
            for model in apps.get_models()
            if model._meta.app_label in PROJECT_APPS
            and not admin.site.is_registered(model)
        ]

        self.assertEqual(missing, [])

    def test_the_activity_admin_exposes_the_class_and_local_flag(self):
        activity_admin = admin.site._registry[
            apps.get_model("pedagogy", "Activity")
        ]

        self.assertIn("classe", activity_admin.list_display)
        self.assertIn("is_local", activity_admin.list_display)
        self.assertIn("classe", activity_admin.list_filter)
        self.assertIn("is_local", activity_admin.list_filter)

    def test_an_administrator_can_open_every_model_list(self):
        self.admin.is_staff = True
        self.admin.save(update_fields=["is_staff"])
        self.login(self.admin)

        for model in apps.get_models():
            if model._meta.app_label not in PROJECT_APPS:
                continue
            with self.subTest(model=model._meta.label):
                url = reverse(
                    f"admin:{model._meta.app_label}_{model._meta.model_name}_changelist"
                )
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
