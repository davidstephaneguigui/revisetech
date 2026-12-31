from django.urls import path

from . import views
from .views.invitation import student_invitation

urlpatterns = [
    path('dashboard/', views.dashboard_redirect, name='dashboard_redirect'),
    path(
        'inscription/<int:student_id>/<str:token>/',
        student_invitation,
        name='student_invitation',
    ),
]