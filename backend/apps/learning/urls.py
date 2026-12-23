from django.urls import path, re_path
from django.views.generic import RedirectView

from . import views

urlpatterns = [
    path('', views.student_home, name='student_home'),
    path(
        'home/',
        RedirectView.as_view(pattern_name='student_home'),
        name='student_space_home',
    ),
    path('apercu/<int:student_id>/', views.preview_start, name='preview_start'),
    path('apercu/quitter/', views.preview_stop, name='preview_stop'),
    path('apercu/catalogue/', views.preview_catalogue, name='preview_catalogue'),
    re_path(r'^outils/(?:convertisseur|electricite|logique)/?$', views.student_home),
    re_path(r"^classeur(?:/sequence/[0-9]+(?:/activite/[0-9]+)?)?/?$", views.student_home),
    re_path(r"^defis(?:/quiz/[^/]+)?/?$", views.student_home),
    re_path(
        r"^programme/?$",
        RedirectView.as_view(pattern_name="student_progression"),
    ),
    re_path(r"^progression/?$", views.student_home, name="student_progression"),   
    path('join/', views.join_class, name='join_class'),
    path('api/defis/', views.api_student_challenges, name='api_student_challenges'),
    path(
        'api/defis/<int:activity_id>/attempts/',
        views.api_student_challenge_attempts,
        name='api_student_challenge_attempts',
    ),
    path(
        'api/progression/',
        views.api_student_progression,
        name='api_student_progression',
    ),
    path(
        'api/progression/order/',
        views.api_reorder_progression,
        name='api_reorder_progression',
    ),
    path(
        'api/progression/<int:sequence_id>/postpone/',
        views.api_postpone_sequence,
        name='api_postpone_sequence',
    ),
     path(
        'api/sequences/<int:sequence_id>/sessions/',
        views.api_student_sequence_sessions,
        name='api_student_sequence_sessions',
    ),
    path(
        'api/sequences/<int:sequence_id>/sessions/order/',
        views.api_reorder_sequence_sessions,
        name='api_reorder_sequence_sessions',
    ),
    path(
        'api/sessions/<int:session_id>/postpone/',
        views.api_postpone_session,
        name='api_postpone_session',
    ),
    path(
        'api/suggestions/',
        views.api_student_suggestions,
        name='api_student_suggestions',
    ),
    path(
        'api/suggestions/read/',
        views.api_mark_suggestions_read,
        name='api_mark_suggestions_read',
    ),
    path(
        'api/suggestions/<int:suggestion_id>/read/',
        views.api_mark_suggestion_read,
        name='api_mark_suggestion_read',
    ),
    path(
        'api/suggestions/clear/',
        views.api_clear_read_suggestions,
        name='api_clear_read_suggestions',
    ),    
    path('api/sequences/', views.api_student_sequences, name='api_student_sequences'),
    path('api/sequences/<int:sequence_id>/activities/', 
         views.api_student_sequence_activities, 
         name='api_student_sequence_activities',
    ),
    path('api/score/', views.api_student_score, name='api_student_score'),
    path('score', views.student_home),
    path('score/', views.student_home, name='student_score'),
    path('api/quiz/<int:activity_id>/submit/', views.api_submit_quiz, name='api_submit_quiz'),
    path('api/quiz/<int:activity_id>/', views.api_get_quiz, name='api_get_quiz'),
    path(
        'api/whiteboard/<int:activity_id>/',
        views.api_get_whiteboard,
        name='api_get_whiteboard',
    ),
    path(
        'api/whiteboard/<int:activity_id>/submit/',
        views.api_submit_whiteboard,
        name='api_submit_whiteboard',
    ),    
]