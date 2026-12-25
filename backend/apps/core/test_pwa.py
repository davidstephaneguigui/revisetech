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

    def test_the_server_declares_the_manifest_mime_type(self):
        self.assertEqual(
            settings.WHITENOISE_MIMETYPES.get(".webmanifest"),
            "application/manifest+json",
        )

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

    def test_a_teacher_gets_no_pwa_manifest_or_install_prompt(self):
        for user, page in (
            (self.teacher, "teacher_space_home"),
            (self.designer, "designer_space_home"),
            (self.regulator2, "regulator_space_home"),
        ):
            with self.subTest(account=user.username):
                self.login(user)
                response = self.client.get(reverse(page))
                self.assertNotContains(response, "pwa/manifest")
                self.assertNotContains(
                    response,
                    'rel="apple-touch-icon"',
                )
                self.assertNotContains(
                    response,
                    'name="apple-mobile-web-app-capable"',
                )
                self.assertNotContains(response, "js/pwa-install.js")
                self.assertNotContains(response, "data-pwa-install")
                self.assertNotContains(response, "Installer l’application")

    def test_the_login_page_gets_the_manifest_before_sign_in(self):
        response = self.client.get(reverse("login"))

        self.assertContains(response, "pwa/manifest.webmanifest")
        self.assertContains(response, "pwa/apple-touch-icon.png")
        self.assertContains(response, "js/pwa-install.js")
        self.assertContains(response, 'id="dashboardMenu"')
        self.assertContains(response, "data-pwa-install")

    def test_the_templates_carry_the_ios_install_metadata_and_prompt(self):
        for user, page in (
            (self.student, "student_home"),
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
                self.assertNotContains(response, 'id="pwa-install-dialog"')
                self.assertNotContains(response, "Sur l’écran d’accueil")

    def test_the_install_button_lives_in_the_burger_menu(self):
        login = self.client.get(reverse("login"))
        self.assertContains(login, "data-pwa-install")
        self.assertContains(login, "Installer l’application")
        self.assertNotContains(login, "data-pwa-install-root")

        self.login(self.student)
        student_home = self.client.get(reverse("student_home"))
        self.assertContains(student_home, "pwa/manifest-eleve.webmanifest")
        self.assertContains(student_home, "js/pwa-install.js")

        arena_header = (
            Path(settings.BASE_DIR).parent
            / "frontend"
            / "src"
            / "app"
            / "ArenaHeader.jsx"
        ).read_text(encoding="utf-8")
        self.assertIn("data-pwa-install", arena_header)
        self.assertIn("Installer l’application", arena_header)

        student_hub = (
            Path(settings.BASE_DIR).parent
            / "frontend"
            / "src"
            / "features"
            / "accueil"
            / "StudentHub.jsx"
        ).read_text(encoding="utf-8")
        self.assertNotIn("data-pwa-install", student_hub)

    def test_the_install_button_uses_the_native_prompt_without_help(self):
        script = (
            Path(settings.BASE_DIR)
            / "static"
            / "js"
            / "pwa-install.js"
        ).read_text(encoding="utf-8")

        self.assertIn("promptEvent.prompt()", script)
        self.assertIn("navigator.share", script)
        self.assertNotIn("openInstructions", script)
        self.assertNotIn("showModal", script)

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
