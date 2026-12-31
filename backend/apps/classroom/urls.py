"""Classroom URL patterns.

The file is grouped by area, from the teacher's spaces down to the pages a
student opens. Every path is declared with its name and nothing else: templates
reverse by name, never by path.

Every class-related path lives under ``teacher/classes/<id>/``: the hub, the
sequences, the sessions and their activities. One root keeps the tree readable
and removes the old ``class/``, ``classe/`` and ``classes/`` mix.

Two legacy paths remain, as permanent redirects: the teacher root and the old
preparations hub.
"""

from django.urls import path
from django.views.generic import RedirectView

from apps.core.views import space_home

from . import views

urlpatterns = [
    # Teacher space ---------------------------------------------------------
    # Home and class grid.
    path('teacher/', space_home, {'space': 'Enseignant'}, name='teacher_space_home'),
    path(
        'teacher/home/',
        RedirectView.as_view(pattern_name='teacher_space_home'),
        name='teacher_home_legacy',
    ),
    path('teacher/classes/', views.teacher_dashboard, name='teacher_classes'),

    # One class: hub, sequences and students.
    path('teacher/classes/<int:class_id>/', views.class_detail, name='class_detail'),
    path('teacher/classes/<int:class_id>/sequences/', views.class_detail, {'manage_sequences': True}, name='class_sequences'),
    path('teacher/classes/<int:class_id>/students/', views.class_students, name='class_students'),
    path('teacher/classes/<int:class_id>/students/add/', views.student_enrollment, name='class_student_enrollment'),
    path('teacher/classes/<int:class_id>/students/import/', views.import_students_csv, name='import_students_csv'),

    # Results: global grid and one class.
    path('teacher/results/', views.teacher_results, name='teacher_results'),
    path('teacher/results', RedirectView.as_view(pattern_name='teacher_results', permanent=True), name='teacher_results_legacy'),
    path('teacher/classes/<int:class_id>/results/', views.class_results, name='class_results'),

    # Student directory and profiles.
    path('teacher/students/', views.student_directory, name='student_directory'),
    path('teacher/students/add/', views.student_enrollment, name='student_enrollment'),
    path('teacher/students/<int:student_id>/', views.student_profile, name='student_profile'),
    path('teacher/students/<int:student_id>/results/', views.student_results, name='student_results'),
    path(
        'teacher/students/<int:student_id>/whiteboards/<int:activity_id>/',
        views.teacher_whiteboard,
        name='teacher_whiteboard',
    ),   
    path('teacher/students/<int:student_id>/activation/', views.generate_student_activation, name='generate_student_activation'),
    path(
        'teacher/students/<int:student_id>/invitation/',
        views.resend_student_invitation,
        name='resend_student_invitation',
    ),
    path('teacher/student/<int:student_id>/', RedirectView.as_view(pattern_name='student_profile', permanent=True), name='student_profile_legacy'),
    path('teacher/student/<int:student_id>/results/', RedirectView.as_view(pattern_name='student_results', permanent=True), name='student_results_legacy'),
    path('teacher/student/<int:student_id>/activation/', RedirectView.as_view(pattern_name='generate_student_activation', permanent=True), name='generate_student_activation_legacy'),
    
    # Preparations: the sequence grid, prepared sessions and the activity bank.
    path('teacher/contents/sessions/', views.teacher_sessions, name='teacher_sessions'),
    path('teacher/contents/sessions/new/', views.teacher_preparation_new, name='teacher_preparation_new'),
    path('teacher/contents/activities/<int:activity_id>/import/', views.import_global_activity, name='import_global_activity'),
    
    # Class work ------------------------------------------------------------
    # A class follows a sequence; a session is prepared, then its activities are selected and ordered.
    path('teacher/classes/<int:class_id>/sequences/<int:sequence_id>/', views.class_sequence_detail, name='class_sequence_detail'),
    path('teacher/classes/<int:class_id>/sequences/<int:sequence_id>/sessions/<int:session_id>/move/<str:direction>/', views.move_session, name='move_session'),
    path('teacher/classes/<int:class_id>/sessions/<int:session_id>/prepare/', views.prepare_session, name='prepare_session'),
    path('teacher/classes/<int:class_id>/sessions/<int:session_id>/toggle/', views.toggle_session_completion, name='toggle_session_completion'),
    path('teacher/classes/<int:class_id>/sessions/<int:session_id>/inclusion/', views.set_session_inclusion, name='set_session_inclusion'),
     path(
        'teacher/classes/<int:class_id>/sequences/<int:sequence_id>/progression-lock/',
        views.set_sequence_progression_lock,
        name='set_sequence_progression_lock',
    ),
    path(
        'teacher/classes/<int:class_id>/sessions/<int:session_id>/progression-lock/',
        views.set_session_progression_lock,
        name='set_session_progression_lock',
    ),
    path('teacher/classes/<int:class_id>/sessions/<int:session_id>/activities/add-local/', views.create_local_activity, name='create_local_activity'),
    path('teacher/classes/<int:class_id>/sessions/<int:session_id>/activities/generate/', views.local_activity_generation, name='local_activity_generation'),
    path('teacher/classes/<int:class_id>/sessions/<int:session_id>/activities/<int:activity_id>/edit/', views.edit_local_activity, name='edit_local_activity'),    
    path('teacher/classes/<int:class_id>/sessions/<int:session_id>/activities/add-existing/', views.add_existing_activity, name='add_existing_activity'),
    path('teacher/classes/<int:class_id>/activities/<int:activity_id>/toggle-usage/', views.toggle_activity_usage, name='toggle_activity_usage'),
    path('teacher/classes/<int:class_id>/sessions/<int:session_id>/activities/<int:activity_id>/move/<str:direction>/', views.move_activity, name='move_activity'),

    # Student space ---------------------------------------------------------
    path('suggestions/', views.suggestion_list, name='suggestion_list'),
]