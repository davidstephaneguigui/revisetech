"""Roles: hierarchy and access control for reserved spaces."""

from django.contrib.auth.models import AnonymousUser, Group, Permission
from django.core.cache import cache
from django.urls import reverse

from apps.accounts.decorators import get_user_roles
from apps.accounts.models import User
from apps.testing import RevisetechTestCase, make_user

# Dashboard of each space, and minimum role required to enter
SPACES = {
        "teacher_classes": "teacher",
        "designer_dashboard": "designer",
        "regulator_space_home": "regulator2",
    }

class RoleTests(RevisetechTestCase):
    def test_anonymous_user_has_no_role(self):
        self.assertEqual(get_user_roles(AnonymousUser()), set())

    def test_student_has_only_the_student_role(self):
        self.assertEqual(get_user_roles(self.student), {"Élève"})

    def test_teacher_is_also_a_student(self):
        self.assertEqual(get_user_roles(self.teacher), {"Enseignant", "Élève"})

    def test_designer_is_also_a_teacher_and_a_student(self):
        self.assertEqual(
            get_user_roles(self.designer),
            {"Concepteur", "Enseignant", "Élève"},
        )

    def test_regulator_gets_every_role_but_administrator(self):
        self.assertEqual(
            get_user_roles(self.regulator),
            {"Régulateur", "Concepteur", "Enseignant", "Élève"},
        )

    def test_administrator_gets_every_role(self):
        self.assertEqual(
            get_user_roles(self.admin),
            {"Administrateur", "Régulateur", "Concepteur", "Enseignant", "Élève"},
        )

    def test_roles_are_not_inherited(self):
        user = make_user("plain_regulator")
        user.groups.add(Group.objects.get(name="Régulateur"))
        self.assertEqual(get_user_roles(user), {"Régulateur"})

    def test_superuser_without_groups_has_no_role(self):
        root = make_user("root")
        root.is_superuser = True
        root.save()
        self.assertEqual(get_user_roles(root), set())


class SpaceAccessTests(RevisetechTestCase):
    def test_anonymous_is_sent_to_login(self):
        for url_name in SPACES:
            with self.subTest(space=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse("login"), response.url)

    def test_student_gets_403_on_every_reserved_space(self):
        self.login(self.student)
        for url_name in SPACES:
            with self.subTest(space=url_name):
                self.assertEqual(self.client.get(reverse(url_name)).status_code, 403)

    def test_each_role_opens_its_own_space(self):
        for url_name, attribute in SPACES.items():
            with self.subTest(space=url_name):
                self.login(getattr(self, attribute))
                self.assertEqual(self.client.get(reverse(url_name)).status_code, 200)

    def test_teacher_cannot_open_higher_spaces(self):
        self.login(self.teacher)
        for url_name in ("designer_dashboard", "regulator_space_home"):
            with self.subTest(space=url_name):
                self.assertEqual(self.client.get(reverse(url_name)).status_code, 403)

    def test_designer_cannot_open_regulator_space(self):
        self.login(self.designer)
        self.assertEqual(
            self.client.get(reverse("regulator_space_home")).status_code,
            403,
        )

    def test_regulator_opens_lower_spaces_by_inheritance(self):
        self.login(self.regulator)
        for url_name in SPACES:
            with self.subTest(space=url_name):
                self.assertEqual(self.client.get(reverse(url_name)).status_code, 200)


class AdminAccountCreationTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.admin.is_staff = True
        self.admin.is_superuser = True
        self.admin.save()
        self.login(self.admin)

    def test_creating_a_designer_grants_the_three_default_roles(self):
        response = self.client.post(
            reverse("admin:accounts_user_add"),
            {
                "username": "nouveau_concepteur",
                "role": "Concepteur",
                "password1": "un-mot-de-passe-solide-42",
                "password2": "un-mot-de-passe-solide-42",
                "_save": "Enregistrer",
            },
        )
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(username="nouveau_concepteur")
        self.assertEqual(
            set(user.groups.values_list("name", flat=True)),
            {"Concepteur", "Enseignant", "Élève"},
        )

    def test_creating_an_administrator_opens_the_admin_site(self):
        self.client.post(
            reverse("admin:accounts_user_add"),
            {
                "username": "nouvel_admin",
                "role": "Administrateur",
                "password1": "un-mot-de-passe-solide-42",
                "password2": "un-mot-de-passe-solide-42",
                "_save": "Enregistrer",
            },
        )
        user = User.objects.get(username="nouvel_admin")
        self.assertTrue(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(
            set(user.groups.values_list("name", flat=True)),
            {"Administrateur", "Régulateur", "Concepteur", "Enseignant", "Élève"},
        )

    def test_the_administrator_group_holds_every_permission(self):
        group = Group.objects.get(name="Administrateur")
        self.assertEqual(group.permissions.count(), Permission.objects.count())


class LoginRateLimitTests(RevisetechTestCase):
    def test_login_is_locked_after_five_failures(self):
        user = make_user("locked_student", "Élève")
        user.set_password("password")
        user.save()

        for _ in range(5):
            self.client.post(
                reverse("login"),
                {"username": "locked_student", "password": "mauvais"},
            )

        response = self.client.post(
            reverse("login"),
            {"username": "locked_student", "password": "password"},
        )

        self.assertNotEqual(response.status_code, 500)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_activation_is_locked_after_five_failures(self):
        cache.clear()
        url = reverse("student_first_login")
        payload = {
            "username": "inconnu",
            "code": "mauvais-code",
            "password1": "mot-de-passe-solide-42",
            "password2": "mot-de-passe-solide-42",
        }
        for _ in range(5):
            self.client.post(url, payload)

        response = self.client.post(url, payload)

        self.assertContains(response, "Trop de tentatives")