from django.urls import path
from django.views.generic import RedirectView

from apps.core.views import space_home

from . import views

urlpatterns = [
    path('teacher/classes/', views.teacher_dashboard, name='teacher_classes'),
    path('teacher/', RedirectView.as_view(pattern_name='teacher_classes', permanent=True), name='teacher_legacy'),
    path('teacher/home/', space_home, {'space': 'Enseignant'}, name='teacher_space_home'),
    path('teacher/classes/<int:class_id>/', views.class_detail, name='class_detail'),
    path('teacher/classes/<int:class_id>/sequences/', views.class_detail, {'manage_sequences': True}, name='class_sequences'),
    path('teacher/classe/<int:class_id>/', RedirectView.as_view(pattern_name='class_detail', permanent=True), name='class_detail_legacy'),
    path('teacher/classe/<int:class_id>/sequences/', RedirectView.as_view(pattern_name='class_sequences', permanent=True), name='class_sequences_legacy'),
    path('teacher/student/<int:student_id>/results/', views.student_results, name='student_results'),
    path('suggestions/', views.suggestion_list, name='suggestion_list'),
    path('teacher/results', views.teacher_results, name='teacher_results'),
    path('teacher/classes/<int:class_id>/results/', views.class_results, name='class_results'),
    path('teacher/class/<int:class_id>/', RedirectView.as_view(pattern_name='class_results', permanent=True), name='class_results_legacy'),
    path('teacher/students/', views.student_directory, name='student_directory'),
    path('teacher/student/<int:student_id>/', views.student_profile, name='student_profile'),
    path('teacher/student/<int:student_id>/activation/', views.generate_student_activation, name='generate_student_activation'),
    path('teacher/classes/<int:class_id>/students/', views.class_students, name='class_students'),
    path('teacher/classe/<int:class_id>/students/', RedirectView.as_view(pattern_name='class_students', permanent=True), name='class_students_legacy'),
    path('teacher/students/add/', views.student_enrollment, name='student_enrollment'),
    path('teacher/classes/<int:class_id>/students/add/', views.student_enrollment, name='class_student_enrollment'),
    path('teacher/classe/<int:class_id>/students/add/', RedirectView.as_view(pattern_name='class_student_enrollment', permanent=True), name='class_student_enrollment_legacy'),
    path('class/<int:class_id>/import-csv/', views.import_students_csv, name='import_students_csv'),
    path('class/<int:class_id>/session/<int:session_id>/toggle/', views.toggle_session_completion, name='toggle_session_completion'),
    path('class/<int:class_id>/session/<int:session_id>/inclusion/', views.set_session_inclusion, name='set_session_inclusion'),
    path('class/<int:class_id>/session/<int:session_id>/add-local/', views.create_local_activity, name='create_local_activity'),
    path('class/<int:class_id>/sequence/<int:sequence_id>/', views.class_sequence_detail, name='class_sequence_detail'),
    path('class/<int:class_id>/session/<int:session_id>/prepare/', views.prepare_session, name='prepare_session'),
    path('class/<int:class_id>/activity/<int:activity_id>/toggle-usage/', views.toggle_activity_usage, name='toggle_activity_usage'),
    path('class/<int:class_id>/session/<int:session_id>/activity/<int:activity_id>/move/<str:direction>/', views.move_activity, name='move_activity'),
    path('class/<int:class_id>/sequence/<int:sequence_id>/session/<int:session_id>/move/<str:direction>/', views.move_session, name='move_session'),
    path('activity/<int:activity_id>/import/', views.import_global_activity, name='import_global_activity'),
    path('class/<int:class_id>/session/<int:session_id>/add-existing/', views.add_existing_activity, name='add_existing_activity'),
    path('teacher/contents/sessions/new/', views.teacher_preparation_new, name='teacher_preparation_new'),
    path('teacher/contents/', views.teacher_preparations, name='teacher_contents'),
    path('teacher/preparations/', RedirectView.as_view(pattern_name='teacher_contents', permanent=True), name='teacher_contents_legacy'),
]