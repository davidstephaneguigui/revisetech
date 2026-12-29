from django.urls import path

from . import views
from .views.first_login import student_first_login
from .views.invitation import student_invitation

urlpatterns = [
    path('dashboard/', views.dashboard_redirect, name='dashboard_redirect'),
    path('first-login/', student_first_login, name='student_first_login'),
    path(
        'inscription/<int:student_id>/<str:token>/',
        student_invitation,
        name='student_invitation',
    ),
]