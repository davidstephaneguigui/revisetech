from django.urls import path
from django.views.generic import RedirectView

from apps.core.views import space_home

from . import views
from .views.sequences import session_construction_guide
from .views.sessions import (
    activity_construction_guide,
    session_detail_construction_guide,
)

urlpatterns = [
    path('', space_home, {'space': 'Concepteur'}, name='designer_space_home'),
    path(
        'home/',
        RedirectView.as_view(pattern_name='designer_space_home'),
        name='designer_home_legacy',
    ),
    path('sequences/', views.designer_dashboard, name='designer_dashboard'),
    path('validees/', views.designer_validated, name='designer_validated'),
    path(
        'autres/',
        views.designer_other_sequences,
        name='designer_other_sequences',
    ),
    path('prompts/', views.prompt_library, name='prompt_library'),
    path(
        'prompts/schema/<str:kind>/',
        views.prompt_schema,
        name='prompt_schema',
    ),
    path('schemas-et-prompts/', views.construction_guide, name="construction_guide"),    
    path('sequence/<int:sequence_id>/', views.manage_sequence, name='manage_sequence'),
    path(
        "sequence/<int:sequence_id>/caracteristiques/",
        views.save_sequence_characteristics,
        name="save_sequence_characteristics",
    ),    
    path("sequence/<int:sequence_id>/schemas-et-prompts/",
         session_construction_guide,
         name="session_construction_guide",
    ),
    path(
        "sequence/<int:sequence_id>/seances/generer/",
        views.sessions_generation,
        name="sessions_generation",
    ),
    path(
        "session/<int:session_id>/activite/generer/",
        views.activity_generation,
        name="activity_generation",
    ),
    path(
        "session/<int:session_id>/activite/schemas-et-prompts/",
        activity_construction_guide,
        name="activity_construction_guide",
    ),        
    path('generer/sequence/', views.sequence_generation, name="sequence_generation"),
    path("sequence/<int:sequence_id>/session/<int:session_id>/",views.manage_session, name="manage_session"),
    path("session/<int:session_id>/", views.manage_session, name="manage_session"),
    path("session/<int:session_id>/schemas-et-prompts/",
         session_detail_construction_guide,
         name="session_detail_construction_guide",
    ),
    path("session/<int:session_id>/generer/", views.session_generation, name="session_generation"),    
    path('session/<int:session_id>/delete/', views.delete_session, name='delete_session'),
    path(
        "session/<int:session_id>/activity/<int:activity_id>/detach/",
        views.detach_activity_from_session,
        name="detach_activity_from_session",
    ),
    path('activity/<int:activity_id>/questions/', views.manage_quiz_questions, name='manage_quiz_questions'),
    path('question/<int:question_id>/choices/', views.manage_question_choices, name='manage_question_choices'),
    path('question/<int:question_id>/edit/', views.edit_question, name='edit_question'),    
    path('question/<int:question_id>/delete/', views.delete_question, name='delete_question'),
    path('activity/<int:activity_id>/edit/', views.edit_activity, name='edit_activity'),
    path('session/<int:session_id>/edit/', views.edit_session, name='edit_session'),
    path('session/<int:session_id>/move/<str:direction>/', views.move_session, name='move_session'),
    path('sequence/<int:sequence_id>/delete/', views.delete_sequence, name='delete_sequence'),
    path('sequence/<int:sequence_id>/variant/', views.create_variant, name='create_variant'),
    path('sequence/create', views.create_sequence, name='create_sequence'),
    path('activity/<int:activity_id>/propose/', views.propose_activity, name='propose_activity'),
    path('proposals/', views.designer_proposals, name='designer_proposals'),
    path('proposals/<int:proposal_id>/<str:action>/', views.handle_proposal, name='handle_proposal'),
    path('activity-bank/', views.activity_bank, name='activity_bank'),
    path(
        'activity-bank/<int:activity_id>/clone/',
        views.clone_bank_activity,
        name='clone_bank_activity',
    ),
    path(
        'activity/<int:activity_id>/attach/',
        views.attach_activity_to_session,
        name='attach_activity_to_session',
    ),
    path('chapter/<int:chapter_id>/', views.designer_chapter_detail, name='designer_chapter_detail'),
]