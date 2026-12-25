from django.urls import path
from django.views.generic import RedirectView

from apps.core.views import space_home

from .views import publishing as publishing_views
from .views import review as review_views

urlpatterns = [
    path('', space_home, {'space': 'Régulateur'}, name='regulator_space_home'),
    path(
        'home/',
        RedirectView.as_view(pattern_name='regulator_space_home'),
        name='regulator_home_legacy',
    ),
    path(
        'tovalidate/',
        review_views.regulator_to_validate,
        name='regulator_to_validate',
    ),
    path(
        'validated/',
        review_views.regulator_validated,
        name='regulator_validated',
    ),
    path(
        'results/',
        review_views.regulator_results,
        name='regulator_results',
    ),
    # Legacy regulator queues lead to their dedicated pages.
    path(
        'review/',
        RedirectView.as_view(
            pattern_name='regulator_to_validate', permanent=True
        ),
        name='regulator_review_legacy',
    ),
    path(
        'publishing/',
        RedirectView.as_view(
            pattern_name='regulator_validated', permanent=True
        ),
        name='regulator_publishing_legacy',
    ),
    path(
        'sequence/<int:sequence_id>/reject/',
        review_views.reject_sequence,
        name='reject_sequence',
    ),
    path(
        'sequence/<int:sequence_id>/invalidate/',
        review_views.invalidate_sequence,
        name='invalidate_sequence',
    ),
    path(
        'sequence/<int:sequence_id_1>/compare/',
        review_views.compare_sequences,
        name='compare_sequences',
    ),
    path(
        'sequence/<int:sequence_id>/submit-content/',
        review_views.submit_content,
        name='submit_content',
    ),
    path(
        'sequence/<int:sequence_id>/validate-content/',
        review_views.validate_content,
        name='validate_content',
    ),
    path(
        'chapter/<int:chapter_id>/',
        review_views.regulator_chapter_detail,
        name='regulator_chapter_detail',
    ),
    path(
        'sequence/<int:sequence_id>/request_review/',
        publishing_views.request_second_review,
        name='request_second_review',
    ),
    path(
        'sequence/<int:sequence_id>/stats/',
        publishing_views.sequence_stats,
        name='sequence_stats',
    ),
    path(
        'sequence/<int:sequence_id>/exam/',
        publishing_views.regulator_sequence_exam,
        name='regulator_sequence_exam',
    ),
    path(
        'sequence/<int:sequence_id>/rank/',
        publishing_views.set_sequence_program_rank,
        name='set_sequence_program_rank',
    ),
    path(
        'sessions/<int:session_id>/exam/',
        publishing_views.regulator_session_exam,
        name='regulator_session_exam',
    ),
]
