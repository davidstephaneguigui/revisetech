from django.urls import path, re_path

from . import views

urlpatterns = [
    path('', views.student_home, name='student_home'),
    re_path(r'^outils/(?:convertisseur|electricite|logique)/?$', views.student_home),
    path('join/', views.join_class, name='join_class'),
    path('progression/', views.student_progression, name='student_progression'),
    path('api/quiz/<int:activity_id>/submit/', views.api_submit_quiz, name='api_submit_quiz'),
    path('api/quiz/<int:activity_id>/', views.api_get_quiz, name='api_get_quiz'),
]