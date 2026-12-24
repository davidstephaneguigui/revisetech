import json
from pathlib import Path

from django.contrib.staticfiles import finders
from django.test import SimpleTestCase
from django.urls import reverse

from apps.testing import RevisetechTestCase

MANIFESTS = {
    "pwa/manifest.webmanifest": "/",
    "pwa/manifest-eleve.webmanifest": "/eleve/",
}


class PwaManifestTests(SimpleTestCase):
    def test_the_manifests_are_valid_and_point_to_existing_icons(self):
        for name, start_url in MANIFESTS.items():
            path = finders.find(name)
            self.assertIsNotNone(path, name)
            manifest = json.loads(Path(path).read_text(encoding="utf-8"))
            self.assertEqual(manifest["name"], "Revisetech")
            self.assertEqual(manifest["start_url"], start_url)
            self.assertEqual(manifest["scope"], "/")
            self.assertEqual(manifest["display"], "standalone")
            self.assertEqual(manifest["theme_color"], "#6a1b9a")
            sizes = {icon["sizes"] for icon in manifest["icons"]}
            self.assertTrue({"192x192", "512x512"}.issubset(sizes))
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
