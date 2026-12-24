"""Content browsing: what the student sees, data integrity."""

from django.urls import reverse

from apps.classroom.models import (
    Classe,
)
from apps.pedagogy.models import (
    Chapter,
    Matiere,
)
from apps.testing import RevisetechTestCase


class HierarchicalPathTests(RevisetechTestCase):
    """The address carries its parents, and the old address redirects."""

    def test_chapter_is_served_under_its_own_subject(self):
        self.login(self.designer)
        url = reverse(
            "catalogue_chapter", args=[self.subject.id, self.chapter.id]
        )
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_chapter_under_another_subject_is_hidden(self):
        other = Matiere.objects.create(name="Français", creator=self.designer)
        self.login(self.designer)
        url = reverse("catalogue_chapter", args=[other.id, self.chapter.id])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_old_chapter_address_redirects_for_good(self):
        self.login(self.teacher)
        response = self.client.get(f"/chapitre/{self.chapter.id}/")
        self.assertEqual(response.status_code, 301)
        self.assertEqual(
            response["Location"],
            f'{reverse("teacher_catalogue_index")}?chapitre={self.chapter.id}',
        )

    def test_old_sequence_address_redirects_for_good(self):
        sequence = self.make_sequence(status="VALIDATED")
        self.login(self.teacher)
        response = self.client.get(f"/sequence/{sequence.id}/")
        self.assertEqual(response.status_code, 301)
        self.assertEqual(
            response["Location"],
            reverse(
                "teacher_catalogue_sequence",
                args=[self.subject.id, self.chapter.id, sequence.id],
            ),
        )

    def test_session_under_another_sequence_is_hidden(self):
        sequence = self.make_sequence(name="La bonne")
        other = self.make_sequence(name="L'autre")
        session = self.make_session(sequence)
        self.login(self.designer)
        url = reverse(
            "catalogue_session",
            args=[self.subject.id, self.chapter.id, other.id, session.id],
        )
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_old_session_address_redirects_for_good(self):
        sequence = self.make_sequence()
        session = self.make_session(sequence)
        self.login(self.teacher)
        response = self.client.get(f"/seance/{session.id}/")
        self.assertEqual(response.status_code, 301)
        self.assertEqual(
            response["Location"],
            reverse(
                "teacher_catalogue_session",
                args=[
                    self.subject.id,
                    self.chapter.id,
                    sequence.id,
                    session.id,
                ],
            ),
        )



class ContentsPagesTests(RevisetechTestCase):
    """My content: from subject to session, one level per page."""

    def test_catalogue_is_closed_to_a_teacher_and_a_student(self):
        sequence = self.make_sequence()
        session = self.make_session(sequence)
        pages = {
            "catalogue_index": [],
            "catalogue_subject": [self.subject.id],
            "catalogue_chapter": [self.subject.id, self.chapter.id],
            "catalogue_sequence": [self.subject.id, self.chapter.id, sequence.id],
            "catalogue_session": [self.subject.id, self.chapter.id, sequence.id, session.id],
        }
        for user in (self.student, self.teacher):
            self.login(user)
            for url_name, args in pages.items():
                with self.subTest(user=user.username, page=url_name):
                    self.assertEqual(self.client.get(reverse(url_name, args=args)).status_code, 403)

    def test_index_lists_a_subject_that_has_content(self):
        self.make_sequence()
        self.login(self.designer)
        response = self.client.get(reverse("catalogue_index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.subject.name)

    def test_index_hides_a_subject_without_content(self):
        Matiere.objects.create(name="Français", creator=self.designer)
        self.login(self.designer)
        response = self.client.get(reverse("catalogue_index"))
        self.assertNotContains(response, "Français")

    def test_breadcrumb_labels_run_from_subject_to_session(self):
        sequence = self.make_sequence(name="Binaire")
        session = self.make_session(sequence)
        self.login(self.designer)
        response = self.client.get(
            reverse(
                "catalogue_session",
                args=[
                    self.subject.id,
                    self.chapter.id,
                    sequence.id,
                    session.id,
                ],
            )
        )
        self.assertEqual(
            [step["label"] for step in response.context["breadcrumbs"]],
            [
                "Accueil",
                "Mes contenus",
                self.subject.name,
                self.chapter.name,
                "Binaire",
                session.name,
            ],
        )

    def test_breadcrumb_links_walk_back_up_one_level(self):
        sequence = self.make_sequence()
        session = self.make_session(sequence)
        self.login(self.designer)
        response = self.client.get(
            reverse(
                "catalogue_session",
                args=[
                    self.subject.id,
                    self.chapter.id,
                    sequence.id,
                    session.id,
                ],
            )
        )
        urls = [step["url"] for step in response.context["breadcrumbs"]]
        self.assertEqual(urls[0], reverse("dashboard_home"))
        self.assertEqual(urls[1], reverse("catalogue_index"))
        self.assertEqual(
            urls[2], reverse("catalogue_subject", args=[self.subject.id])
        )
        self.assertEqual(
            urls[3],
            reverse("catalogue_chapter", args=[self.subject.id, self.chapter.id]),
        )
        self.assertEqual(
            urls[4],
            reverse(
                "catalogue_sequence",
                args=[self.subject.id, self.chapter.id, sequence.id],
            ),
        )
        self.assertIsNone(urls[5])

    def test_the_designer_index_does_not_repeat_its_breadcrumb_title(self):
        self.login(self.designer)
        response = self.client.get(reverse("catalogue_index"))
        self.assertNotContains(response, '<h2 class="mb-3">Mes contenus</h2>')



class TeacherCatalogueTests(RevisetechTestCase):
    """The teacher stack only shows assignable sequences."""

    def setUp(self):
        super().setUp()
        self.sequence, self.session, self.quiz = self.make_published_quiz()
        self.login(self.teacher)

    def teacher_pages(self, sequence, session):
        return {
            "teacher_catalogue_index": [],
            "teacher_catalogue_sequence": [self.subject.id, self.chapter.id, sequence.id],
            "teacher_catalogue_session": [self.subject.id, self.chapter.id, sequence.id, session.id],
        }

    def test_an_assignable_sequence_opens_at_every_level(self):
        for url_name, args in self.teacher_pages(self.sequence, self.session).items():
            with self.subTest(page=url_name):
                self.assertEqual(self.client.get(reverse(url_name, args=args)).status_code, 200)

    def test_another_designers_draft_stays_out_of_the_teacher_stack(self):
        private = Matiere.objects.create(name="Français", creator=self.other_designer)
        private_chapter = Chapter.objects.create(name="Chapitre privé", matiere=private)
        draft = self.make_sequence(status="DRAFT", name="Brouillon d'autrui", creator=self.other_designer, chapter=private_chapter)
        draft_session = self.make_session(draft)
        index_page = self.client.get(reverse("teacher_catalogue_index"))
        self.assertNotContains(index_page, "Français")
        self.assertEqual(self.client.get(reverse("teacher_catalogue_sequence", args=[private.id, private_chapter.id, draft.id])).status_code, 404)
        self.assertEqual(self.client.get(reverse("teacher_catalogue_session", args=[private.id, private_chapter.id, draft.id, draft_session.id])).status_code, 404)

    def test_a_teacher_sees_their_own_submitted_sequence(self):
        submitted = self.make_sequence(status="SUBMITTED", name="Ma soumission", creator=self.teacher)
        session = self.make_session(submitted)
        self.assertEqual(self.client.get(reverse("teacher_catalogue_sequence", args=[self.subject.id, self.chapter.id, submitted.id])).status_code, 200)
        self.assertEqual(self.client.get(reverse("teacher_catalogue_session", args=[self.subject.id, self.chapter.id, submitted.id, session.id])).status_code, 200)

    def test_a_student_cannot_open_the_teacher_stack(self):
        self.login(self.student)
        for url_name, args in self.teacher_pages(self.sequence, self.session).items():
            with self.subTest(page=url_name):
                self.assertEqual(self.client.get(reverse(url_name, args=args)).status_code, 403)

    def test_the_teacher_stack_keeps_its_own_links(self):
        index_page = self.client.get(reverse("teacher_catalogue_index"))
        self.assertContains(
            index_page,
            reverse(
                "teacher_catalogue_sequence",
                args=[self.subject.id, self.chapter.id, self.sequence.id],
            ),
        )
        self.assertNotContains(index_page, "/designer/contenus/")
        session_page = self.client.get(
            reverse(
                "teacher_catalogue_session",
                args=[self.subject.id, self.chapter.id, self.sequence.id, self.session.id],
            )
        )
        urls = [step["url"] for step in session_page.context["breadcrumbs"]]
        self.assertEqual(urls[1], reverse("teacher_catalogue_index"))
        self.assertEqual(
            urls[2],
            reverse(
                "teacher_catalogue_sequence",
                args=[self.subject.id, self.chapter.id, self.sequence.id],
            ),
        )
        self.assertIsNone(urls[3])

    def test_the_teacher_index_skips_the_subject_level(self):
        response = self.client.get(reverse("teacher_catalogue_index"))
        self.assertNotContains(
            response, 'href="/teacher/contenus/matiere/%s/"' % self.subject.id
        )
        self.assertEqual(response.context["subject_tabs"], [])
        self.assertContains(response, self.chapter.name)
        self.assertContains(response, self.sequence.name)

    def test_a_chapter_appears_once_however_many_sequences(self):
        self.make_sequence(status="VALIDATED", name="Autre séquence")
        response = self.client.get(reverse("teacher_catalogue_index"))
        self.assertEqual(len(response.context["chapter_tabs"]), 1)
        self.assertEqual(len(response.context["sequence_cards"]), 2)
        self.assertContains(response, "Autre séquence")

    def test_the_chapters_are_tabs_of_the_index(self):
        other = Chapter.objects.create(
            name="Chapitre 2", matiere=self.subject  # gitleaks:allow
        )
        second = self.make_sequence(
            status="VALIDATED", name="Deuxième séquence", chapter=other
        )
        response = self.client.get(reverse("teacher_catalogue_index"))
        self.assertEqual(
            [tab["label"] for tab in response.context["chapter_tabs"]],
            ["Chapitre 1", "Chapitre 2"],
        )
        self.assertContains(response, f"?chapitre={other.id}")
        self.assertNotContains(response, second.name)
        switched = self.client.get(
            reverse("teacher_catalogue_index"), {"chapitre": other.id}
        )
        self.assertContains(switched, second.name)
        self.assertNotContains(switched, self.sequence.name)

    def test_a_second_subject_adds_subject_tabs(self):
        other = Matiere.objects.create(name="Français", creator=self.designer)
        chapter = Chapter.objects.create(name="Lecture", matiere=other)
        self.make_sequence(
            status="VALIDATED", name="Lecture 1", chapter=chapter
        )
        response = self.client.get(reverse("teacher_catalogue_index"))
        self.assertEqual(
            sorted(tab["label"] for tab in response.context["subject_tabs"]),
            ["Français", "Mathématiques"],
        )
        self.assertContains(response, f"?matiere={other.id}")
        switched = self.client.get(
            reverse("teacher_catalogue_index"), {"matiere": other.id}
        )
        self.assertContains(switched, "Lecture 1")
        self.assertNotContains(switched, self.sequence.name)

    def test_the_selected_class_survives_the_tabs(self):
        response = self.client.get(
            reverse("teacher_catalogue_index"), {"classe": self.classe.id}
        )
        self.assertContains(response, "Affectée")
        tab_url = response.context["chapter_tabs"][0]["url"]
        self.assertIn(
            f"?chapitre={self.chapter.id}&classe={self.classe.id}", tab_url
        )

    def test_the_teacher_subject_and_chapter_pages_are_gone(self):
        self.login(self.teacher)
        self.assertEqual(
            self.client.get(
                f"/teacher/contenus/matiere/{self.subject.id}/"
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                f"/teacher/contenus/matiere/{self.subject.id}"
                f"/chapitre/{self.chapter.id}/"
            ).status_code,
            404,
        )

    def test_the_old_subject_address_lands_on_the_index(self):
        self.login(self.teacher)
        self.assertRedirects(
            self.client.get(f"/matiere/{self.subject.id}/"),
            f"{reverse('teacher_catalogue_index')}?matiere={self.subject.id}",
            status_code=301,
            fetch_redirect_response=False,
        )

    def test_the_teacher_index_does_not_repeat_its_breadcrumb_title(self):
        response = self.client.get(reverse("teacher_catalogue_index"))
        self.assertNotContains(
            response,
            '<h3 class="mb-0 fw-bold text-muted">'
            'Bibliothèque de séquences</h3>',
        )
        self.assertContains(response, "nav-pills")
        self.assertNotContains(response, "nav-tabs")



class LegacyAddressTests(RevisetechTestCase):
    """Old addresses lead to the catalogue in a single hop."""

    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence()
        self.session = self.make_session(self.sequence)
        self.login(self.designer)

    def assertPermanentRedirect(self, url, target):
        response = self.client.get(url)
        self.assertRedirects(response, target, status_code=301, fetch_redirect_response=False)

    def test_contents_index_goes_to_the_catalogue(self):
        self.assertPermanentRedirect("/mes-contenus/", reverse("catalogue_index"))

    def test_subject_goes_to_the_catalogue(self):
        self.assertPermanentRedirect(f"/matiere/{self.subject.id}/", reverse("catalogue_subject", args=[self.subject.id]))

    def test_chapter_goes_to_the_catalogue(self):
        self.assertPermanentRedirect(f"/matiere/{self.subject.id}/chapitre/{self.chapter.id}/", reverse("catalogue_chapter", args=[self.subject.id, self.chapter.id]))

    def test_sequence_goes_to_the_catalogue(self):
        self.assertPermanentRedirect(f"/matiere/{self.subject.id}/chapitre/{self.chapter.id}/sequence/{self.sequence.id}/", reverse("catalogue_sequence", args=[self.subject.id, self.chapter.id, self.sequence.id]))

    def test_session_goes_to_the_catalogue(self):
        self.assertPermanentRedirect(f"/matiere/{self.subject.id}/chapitre/{self.chapter.id}/sequence/{self.sequence.id}/seance/{self.session.id}/", reverse("catalogue_session", args=[self.subject.id, self.chapter.id, self.sequence.id, self.session.id]))

    def test_flat_chapter_goes_straight_to_the_catalogue(self):
        self.assertPermanentRedirect(f"/chapitre/{self.chapter.id}/", reverse("catalogue_chapter", args=[self.subject.id, self.chapter.id]))

    def test_flat_sequence_goes_straight_to_the_catalogue(self):
        self.assertPermanentRedirect(f"/sequence/{self.sequence.id}/", reverse("catalogue_sequence", args=[self.subject.id, self.chapter.id, self.sequence.id]))

    def test_flat_session_goes_straight_to_the_catalogue(self):
        self.assertPermanentRedirect(f"/seance/{self.session.id}/", reverse("catalogue_session", args=[self.subject.id, self.chapter.id, self.sequence.id, self.session.id]))

    def test_a_teacher_lands_in_the_teacher_catalogue(self):
        self.login(self.teacher)
        self.assertPermanentRedirect(
            "/mes-contenus/",
            reverse("teacher_catalogue_index"),
        )

    def test_a_teacher_lands_on_the_teacher_sequence(self):
        self.login(self.teacher)
        self.assertPermanentRedirect(
            f"/sequence/{self.sequence.id}/",
            reverse(
                "teacher_catalogue_sequence",
                args=[self.subject.id, self.chapter.id, self.sequence.id],
            ),
        )

    def test_a_double_account_keeps_the_designer_catalogue(self):
        """A designer also holds Enseignant; the old address remains designer."""
        self.login(self.designer)
        self.assertPermanentRedirect(
            "/mes-contenus/",
            reverse("catalogue_index"),
        )

    def test_a_student_gets_403_on_a_legacy_address(self):
        self.login(self.student)
        response = self.client.get("/mes-contenus/")
        self.assertEqual(response.status_code, 403)

    def test_a_chapter_under_another_subject_still_404s(self):
        other = Matiere.objects.create(name="Français", creator=self.designer)
        response = self.client.get(f"/matiere/{other.id}/chapitre/{self.chapter.id}/")
        self.assertEqual(response.status_code, 404)



class TeacherCatalogueAssignmentTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = self.make_sequence(status="VALIDATED")
        args = [
            self.sequence.chapter.matiere.id,
            self.sequence.chapter.id,
            self.sequence.id,
        ]
        self.sequence_url = reverse("teacher_catalogue_sequence", args=args)
        self.assign_url = reverse("teacher_catalogue_assign", args=args)

    def test_teacher_assigns_a_sequence_to_own_class(self):
        self.login(self.teacher)
        response = self.client.post(self.assign_url, {"classe": self.classe.id})
        self.assertRedirects(response, self.sequence_url)
        self.assertIn(self.sequence, self.classe.sequences.all())

    def test_teacher_cannot_assign_to_another_teachers_class(self):
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        self.login(self.teacher)
        response = self.client.post(self.assign_url, {"classe": other.id})
        self.assertEqual(response.status_code, 404)
        self.assertNotIn(self.sequence, other.sequences.all())

    def test_assigning_twice_keeps_a_single_link(self):
        self.login(self.teacher)
        self.client.post(self.assign_url, {"classe": self.classe.id})
        response = self.client.post(self.assign_url, {"classe": self.classe.id})
        self.assertRedirects(response, self.sequence_url)
        self.assertEqual(
            self.classe.sequences.filter(pk=self.sequence.pk).count(),
            1,
        )

    def test_a_draft_sequence_cannot_be_assigned(self):
        draft = self.make_sequence(status="DRAFT", name="Brouillon")
        url = reverse(
            "teacher_catalogue_assign",
            args=[draft.chapter.matiere.id, draft.chapter.id, draft.id],
        )
        self.login(self.teacher)
        response = self.client.post(url, {"classe": self.classe.id})
        self.assertEqual(response.status_code, 404)
        self.assertNotIn(draft, self.classe.sequences.all())

    def test_the_sequence_page_offers_only_the_teachers_classes(self):
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        self.login(self.teacher)
        response = self.client.get(self.sequence_url)
        self.assertContains(response, "Affecter cette séquence")
        self.assertContains(response, self.classe.name)
        self.assertNotContains(response, other.name)
        self.assertContains(response, self.assign_url)

    def test_the_sequence_page_preselects_the_class_came_from(self):
        self.login(self.teacher)
        response = self.client.get(self.sequence_url, {"classe": self.classe.id})
        self.assertContains(response, f'<option value="{self.classe.id}" selected>')
        self.assertContains(
            response,
            reverse("class_sequences", args=[self.classe.id]),
        )
        self.assertContains(response, f"{self.assign_url}?classe={self.classe.id}")

    def test_another_teachers_class_is_ignored_in_the_preselect(self):
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        self.login(self.teacher)
        response = self.client.get(self.sequence_url, {"classe": other.id})
        self.assertContains(response, "Affecter cette séquence")
        self.assertNotContains(response, other.name)

    def test_assigning_from_a_class_keeps_the_class_context(self):
        self.login(self.teacher)
        url = f"{self.assign_url}?classe={self.classe.id}"
        response = self.client.post(url, {"classe": self.classe.id})
        self.assertRedirects(response, f"{self.sequence_url}?classe={self.classe.id}")

