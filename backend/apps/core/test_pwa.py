import json
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders
from django.test import SimpleTestCase
from django.urls import reverse

from apps.testing import RevisetechTestCase

MANIFESTS = {
    "pwa/manifest.webmanifest": ("/", "/"),
    "pwa/manifest-eleve.webmanifest": ("/eleve/", "/eleve/"),
}


class PwaManifestTests(SimpleTestCase):
    def test_the_manifests_are_valid_and_point_to_existing_icons(self):
        for name, (start_url, manifest_id) in MANIFESTS.items():
            path = finders.find(name)
            self.assertIsNotNone(path, name)
            manifest = json.loads(Path(path).read_text(encoding="utf-8"))
            self.assertEqual(manifest["name"], "Revisetech")
            self.assertEqual(manifest["short_name"], "Revisetech")
            self.assertEqual(manifest["lang"], "fr")
            self.assertEqual(manifest["id"], manifest_id)
            self.assertEqual(manifest["start_url"], start_url)
            self.assertEqual(manifest["scope"], "/")
            self.assertEqual(manifest["display"], "standalone")
            self.assertEqual(manifest["theme_color"], "#6a1b9a")
            self.assertEqual(manifest["background_color"], "#ffffff")
            sizes = {icon["sizes"] for icon in manifest["icons"]}
            self.assertTrue({"192x192", "512x512"}.issubset(sizes))
            self.assertTrue(
                any(icon.get("purpose") == "maskable" for icon in manifest["icons"])
            )
            for icon in manifest["icons"]:
                static_name = icon["src"].removeprefix("/static/")
                self.assertIsNotNone(finders.find(static_name), static_name)

    def test_the_icons_exist(self):
        for name in (
            "pwa/icon-192.png",
            "pwa/icon-512.png",
            "pwa/icon-maskable-512.png",
            "pwa/apple-touch-icon.png",
            "pwa/favicon.svg",
        ):
            self.assertIsNotNone(finders.find(name), name)


class PwaTemplateTests(RevisetechTestCase):
    def test_a_student_gets_the_student_manifest(self):
        self.login(self.student)
        response = self.client.get(reverse("student_home"))
        self.assertContains(response, "pwa/manifest-eleve.webmanifest")
        self.assertNotContains(response, "pwa/manifest.webmanifest")
        self.assertContains(response, 'name="theme-color" content="#6a1b9a"')
        self.assertContains(response, "pwa/apple-touch-icon.png")

    def test_a_teacher_gets_the_standard_manifest(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher_space_home"))
        self.assertContains(response, "pwa/manifest.webmanifest")
        self.assertNotContains(response, "pwa/manifest-eleve.webmanifest")

    def test_the_templates_carry_the_ios_install_metadata_and_prompt(self):
        for user, page in (
            (self.student, "student_home"),
            (self.teacher, "teacher_space_home"),
            (None, "login"),
        ):
            with self.subTest(account=user.username if user else "anonymous"):
                if user:
                    self.login(user)
                else:
                    self.client.logout()
                response = self.client.get(reverse(page))
                self.assertContains(
                    response,
                    'rel="apple-touch-icon" sizes="180x180"',
                )
                self.assertContains(
                    response,
                    'name="mobile-web-app-capable" content="yes"',
                )
                self.assertContains(
                    response,
                    'name="apple-mobile-web-app-capable" content="yes"',
                )
                self.assertContains(
                    response,
                    'name="apple-mobile-web-app-status-bar-style" content="default"',
                )
                self.assertContains(response, "js/pwa-install.js")
                self.assertContains(response, "data-pwa-install-root")
                self.assertContains(response, "Sur l’écran d’accueil")

    def test_the_login_and_home_pages_offer_an_install_button(self):
        login = self.client.get(reverse("login"))
        self.assertContains(login, 'data-pwa-install')
        self.assertContains(login, "Installer l’application")

        self.login(self.teacher)
        home = self.client.get(reverse("teacher_space_home"))
        self.assertContains(home, 'data-pwa-install')
        self.assertContains(home, "Installer l’application")

        self.login(self.designer)
        designer_home = self.client.get(reverse("designer_space_home"))
        self.assertContains(designer_home, 'data-pwa-install')

        student_hub = (
            Path(settings.BASE_DIR).parent
            / "frontend"
            / "src"
            / "features"
            / "accueil"
            / "StudentHub.jsx"
        ).read_text(encoding="utf-8")
        self.assertIn("data-pwa-install", student_hub)
        self.assertIn("Installer l’application", student_hub)

    def test_the_service_worker_is_served_from_the_root(self):
        response = self.client.get("/sw.js")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/javascript",
        )
        self.assertEqual(response["Service-Worker-Allowed"], "/")
        self.assertEqual(response["Cache-Control"], "no-cache")
        self.assertIn("fetch", response.content.decode())
