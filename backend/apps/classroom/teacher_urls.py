"""Teacher navigation URLs.

The teacher space has three levels: the entry tiles, the class grid and the
class pages. This module declares the first two only; the historical paths in
``classroom.urls`` stay in place until the cleanup lot retires them.
"""

from django.urls import path
from django.views.generic import RedirectView

from apps.core.views import space_home

from . import views

app_name = 'teacher'

urlpatterns = [
    path('', space_home, {'space': 'Enseignant'}, name='home'),
    path('classes/', views.teacher_dashboard, name='classes'),
    path('preparation/', views.teacher_preparation, name='preparation'),
    path('preparation/sessions/', views.teacher_preparation_sessions, name='preparation_sessions'),
    path('contents/', RedirectView.as_view(pattern_name='teacher:preparation', permanent=True), name='contents_legacy'),
    path('results/', views.teacher_results, name='results'),
    path('results/classes/', views.class_results_index, name='class_results_index'),
    path('results/students/', views.student_results_index, name='student_results_index'),
    path('preparations/', RedirectView.as_view(pattern_name='teacher:preparation', permanent=True), name='preparations_legacy'),
]