"""Espace enseignant : classes, préparation des séances, suivi des élèves."""


from django.urls import reverse

from apps.classroom.models import (
    Classe,
)
from apps.classroom.utils import compute_sequence_stats, get_student_global_progress
from apps.learning.models import (
    Badge,
    Result,
)
from apps.pedagogy.models import Choice, Question
from apps.testing import RevisetechTestCase, make_user


class StatisticsTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence, self.session, self.quiz = self.make_published_quiz(questions=2)

    def result(self, student, score):
        return Result.objects.create(student=student, activity=self.quiz, score=score, max_score=2)

    def test_student_without_result_has_no_progress(self):
        progress = get_student_global_progress(self.student)
        self.assertFalse(progress["has_results"])
        self.assertEqual(progress["percent"], 0)

    def test_global_progress_uses_points_and_credits(self):
        self.result(self.student, 1)
        progress = get_student_global_progress(self.student)
        self.assertTrue(progress["has_results"])
        self.assertEqual(progress["percent"], 50)
        self.assertEqual(progress["points_earned"], 50)
        self.assertEqual(progress["points_total"], 100)
        self.assertEqual(progress["credits_earned"], 0)
        self.assertEqual(progress["credits_total"], 1)

    def test_sequence_stats_give_mean_min_max_and_count(self):
        self.result(self.student, 2)
        self.result(self.outsider, 1)
        self.assertEqual(compute_sequence_stats(self.sequence), (75.0, 50.0, 100.0, 2))

    def test_sequence_stats_can_be_limited_to_a_class(self):
        self.result(self.student, 2)
        self.result(self.outsider, 0)
        self.assertEqual(compute_sequence_stats(self.sequence, self.classe), (100.0, 100.0, 100.0, 1))

    def test_sequence_without_result_has_empty_stats(self):
        self.assertEqual(compute_sequence_stats(self.sequence), (None, None, None, 0))

    def test_score_does_not_change_when_a_question_is_added_later(self):
        """Rapport 3.8 : le score utilise le nombre actuel de questions, pas max_score."""
        self.result(self.student, 1)  # 1 sur 2 le jour de la tentative
        extra = Question.objects.create(activity=self.quiz, text="Ajoutée après", order=3)
        Choice.objects.create(question=extra, text="oui", is_correct=True)
        progress = get_student_global_progress(self.student)
        self.assertEqual(progress["percent"], 50)

    def test_sequence_stats_do_not_change_when_a_question_is_added_later(self):
        self.result(self.student, 1)
        extra = Question.objects.create(activity=self.quiz, text="Ajoutée après", order=3)
        Choice.objects.create(question=extra, text="oui", is_correct=True)
        self.assertEqual(
            compute_sequence_stats(self.sequence),
            (50.0, 50.0, 50.0, 1),
        )



class StudentDirectoryTests(RevisetechTestCase):
    def test_the_grid_lists_every_student_of_the_teacher(self):
        self.login(self.teacher)
        response = self.client.get(reverse("student_directory"))
        self.assertContains(response, self.student.username)
        self.assertContains(
            response,
            reverse("student_profile", args=[self.student.id]),
        )

    def test_the_directory_shows_the_class_tabs(self):
        self.login(self.teacher)
        response = self.client.get(reverse("student_directory"))
        self.assertEqual(response.context["class_tabs"][0]["label"], "Tous")
        self.assertContains(
            response,
            reverse("class_students", args=[self.classe.id]),
        )

    def test_the_add_button_opens_the_first_class_directly(self):
        self.login(self.teacher)
        response = self.client.get(reverse("student_directory"))
        self.assertContains(
            response,
            f"{reverse('student_enrollment')}?class_id={self.classe.id}",
        )

    def test_the_students_page_lists_the_class_in_a_grid(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("class_students", args=[self.classe.id])
        )
        self.assertContains(response, "Tous")
        self.assertContains(
            response,
            'href="%s"' % reverse("student_profile", args=[self.student.id]),
        )

    def test_the_search_lives_in_a_modal(self):
        self.login(self.teacher)
        response = self.client.get(reverse("student_directory"))
        self.assertContains(response, 'data-bs-target="#studentSearchModal"')
        self.assertContains(response, 'id="studentSearchModal"')
        self.assertContains(response, 'name="q"')

    def test_the_search_filters_the_grid(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("student_directory"), {"q": "stud2"}
        )
        self.assertContains(response, "stud2")
        self.assertNotContains(
            response,
            'href="%s"' % reverse("student_profile", args=[self.student.id]),
        )

    def test_another_teachers_student_stays_out(self):
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        other.students.add(self.outsider)
        self.login(self.teacher)
        response = self.client.get(reverse("student_directory"))
        self.assertNotContains(response, self.outsider.username)



class TeacherResultsTests(RevisetechTestCase):
    def setUp(self):
        super().setUp()
        self.sequence, self.session, self.quiz = self.make_published_quiz(questions=2)

    def result(self, student, score):
        return Result.objects.create(
            student=student, activity=self.quiz, score=score, max_score=2
        )

    def test_the_global_page_counts_classes_and_students(self):
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:results"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["classes_count"], 1)
        self.assertEqual(response.context["students_count"], 1)
        self.assertEqual(response.context["students_with_result"], 0)

    def test_activities_per_student_counts_each_activity_once(self):
        self.result(self.student, 1)
        self.result(self.student, 2)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:results"))
        self.assertEqual(response.context["activities_done"], 1)
        self.assertEqual(response.context["activities_per_student"], 1.0)
        self.assertEqual(response.context["active_students"], 1)

    def test_the_average_ignores_students_without_score(self):
        self.classe.students.add(self.outsider)
        self.result(self.student, 1)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:results"))
        self.assertEqual(response.context["general_average"], 50.0)
        self.assertEqual(response.context["students_with_result"], 1)
        self.assertEqual(response.context["students_count"], 2)

    def test_the_median_differs_from_the_average(self):
        third = make_user("stud3", "Élève")
        self.classe.students.add(self.outsider, third)
        self.result(self.student, 0)
        self.result(self.outsider, 0)
        self.result(third, 2)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:results"))
        self.assertEqual(response.context["general_average"], 33.3)
        self.assertEqual(response.context["median"], 0.0)

    def test_the_page_hides_another_teachers_class(self):
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        other.students.add(self.outsider)
        self.result(self.outsider, 2)
        self.result(self.student, 1)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:results"))
        self.assertEqual(response.context["students_count"], 1)
        self.assertEqual(response.context["general_average"], 50.0)

    def test_class_results_page_offers_the_other_classes(self):
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.teacher,
        )
        self.login(self.teacher)
        response = self.client.get(reverse("class_results", args=[self.classe.id]))
        self.assertContains(response, "Toutes")
        self.assertContains(response, reverse("teacher:results"))
        self.assertContains(response, other.name)
        self.assertContains(response, reverse("class_results", args=[other.id]))

    def test_the_class_results_page_hides_the_student_list(self):
        self.result(self.student, 1)
        self.login(self.teacher)
        response = self.client.get(
            reverse("class_results", args=[self.classe.id])
        )
        self.assertNotContains(response, "classResultsAccordion")
        self.assertNotContains(response, "Voir le profil")
        # La modale de suggestion garde la sélection des élèves.
        self.assertContains(response, 'name="students"')

    def test_the_class_page_shows_the_same_cards_as_the_global_page(self):
        self.result(self.student, 1)
        self.login(self.teacher)
        response = self.client.get(reverse("class_results", args=[self.classe.id]))
        self.assertEqual(response.context["stats"]["average"], 50.0)
        self.assertEqual(response.context["stats"]["active_students"], 1)
        self.assertContains(response, "Élèves actifs")
        self.assertContains(response, "Temps par activité")

    def test_the_global_page_offers_a_class_results_menu(self):
        second = Classe.objects.create(
            name="6ème B", level="6ème", specialty="Générale",
            main_teacher=self.teacher,
        )
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:results"))
        self.assertContains(response, "Résultats d'une classe")
        self.assertContains(
            response, reverse("class_results", args=[self.classe.id])
        )
        self.assertContains(
            response, reverse("class_results", args=[second.id])
        )

    def test_the_class_list_address_is_gone(self):
        self.login(self.teacher)
        self.assertEqual(
            self.client.get("/teacher/results/classes/").status_code, 404
        )

    def test_the_class_results_page_links_to_students_and_global_results(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("class_results", args=[self.classe.id])
        )
        self.assertContains(
            response,
            f'{reverse("teacher:student_results_index")}'
            f'?classe={self.classe.id}',
        )
        self.assertContains(
            response, 'href="%s"' % reverse("teacher:results")
        )

    def test_the_student_list_can_be_limited_to_one_class(self):
        other = Classe.objects.create(
            name="6ème B", level="6ème", specialty="Générale",
            main_teacher=self.teacher,
        )
        other.students.add(self.outsider)
        self.login(self.teacher)
        response = self.client.get(
            reverse("teacher:student_results_index"),
            {"classe": other.id},
        )
        self.assertEqual(response.context["students_count"], 1)
        self.assertEqual(response.context["classe"], other)
        self.assertContains(
            response,
            reverse("student_results", args=[self.outsider.id]),
        )
        self.assertNotContains(
            response,
            reverse("student_results", args=[self.student.id]),
        )

    def test_the_student_list_opens_each_students_results(self):
        self.result(self.student, 1)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:student_results_index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("student_results", args=[self.student.id]))
        self.assertEqual(response.context["student_data"][0]["score"], 50.0)

    def test_the_student_list_shows_sequences_average_and_badges(self):
        self.result(self.student, 1)
        Badge.objects.create(student=self.student, sequence=self.sequence)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:student_results_index"))
        progress = response.context["student_data"][0]["progress"]
        self.assertEqual(
            (progress["sequences_done"], progress["sequences_total"], progress["badges"]),
            (1, 1, 1),
        )
        self.assertEqual(progress["percent"], 50)
        self.assertContains(response, "Badges obtenus")

    def test_the_student_page_shows_the_cards_and_the_sequence_chart(self):
        self.result(self.student, 1)
        self.login(self.teacher)
        response = self.client.get(reverse("student_results", args=[self.student.id]))
        self.assertEqual(response.context["stats"]["badges"], 0)
        self.assertEqual(response.context["chart"][0]["percent"], 50)
        self.assertContains(response, "Score par séquence")

    def test_the_student_list_hides_another_teachers_students(self):
        other = Classe.objects.create(
            name="2nde B", level="Seconde", specialty="SNT",
            main_teacher=self.other_teacher,
        )
        other.students.add(self.outsider)
        self.result(self.outsider, 2)
        self.login(self.teacher)
        response = self.client.get(reverse("teacher:student_results_index"))
        self.assertEqual(response.context["students_count"], 1)
        self.assertNotContains(response, self.outsider.username)

    def test_a_student_cannot_open_the_results_lists(self):
        self.login(self.student)
        self.assertEqual(
            self.client.get(
                reverse("teacher:student_results_index")
            ).status_code,
            403,
        )

    def test_the_class_results_page_reserves_space_for_charts(self):
        self.login(self.teacher)
        response = self.client.get(reverse("class_results", args=[self.classe.id]))
        self.assertContains(response, 'id="detail-charts"')
        self.assertContains(response, "Graphiques détaillés à venir")

    def test_the_student_results_breadcrumbs_stay_in_results(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("student_results", args=[self.student.id])
        )
        breadcrumbs = response.context["breadcrumbs"]
        results_list_url = (
            f"{reverse('teacher:student_results_index')}"
            f"?classe={self.classe.id}"
        )

        self.assertEqual(
            [crumb["label"] for crumb in breadcrumbs],
            [
                "Accueil",
                "Résultats",
                "Par élève",
                self.classe.name,
                "Résultats : stud",
            ],
        )
        self.assertEqual(breadcrumbs[1]["url"], reverse("teacher:results"))
        self.assertEqual(
            breadcrumbs[2]["url"],
            reverse("teacher:student_results_index"),
        )
        self.assertEqual(breadcrumbs[3]["url"], results_list_url)
        self.assertContains(
            response,
            f'href="{results_list_url}"',
        )
        self.assertContains(response, "Retour aux résultats")

    def test_every_student_results_breadcrumb_opens_an_allowed_page(self):
        self.login(self.teacher)
        response = self.client.get(
            reverse("student_results", args=[self.student.id])
        )
        urls = [
            crumb["url"]
            for crumb in response.context["breadcrumbs"]
            if crumb["url"]
        ]

        for url in urls:
            with self.subTest(url=url):
                page = self.client.get(url, follow=True)
                self.assertEqual(page.status_code, 200)

