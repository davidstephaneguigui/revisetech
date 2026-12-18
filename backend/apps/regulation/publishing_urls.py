from django.urls import path

from .views import publishing as views

urlpatterns = [
    path('', views.regulator_publishing_dashboard, name='regulator_publishing_dashboard'),
    path('sequence/<int:sequence_id>/request_review/', views.request_second_review, name='request_second_review'),
    path('sequence/<int:sequence_id>/stats/', views.sequence_stats, name='sequence_stats'),
    path('sequence/<int:sequence_id>/exam/', views.regulator_sequence_exam, name='regulator_sequence_exam'),
    path(
        'sequence/<int:sequence_id>/rank/',
        views.set_sequence_program_rank,
        name='set_sequence_program_rank',
    ),    
    path(
        'sessions/<int:session_id>/exam/',
        views.regulator_session_exam,
        name='regulator_session_exam',
    ),
]
