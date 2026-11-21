from django.urls import path

from . import views
from .views.first_login import student_first_login

urlpatterns = [
    path('dashboard/', views.dashboard_redirect, name='dashboard_redirect'),
    path('first-login/', student_first_login, name='student_first_login'),
]
