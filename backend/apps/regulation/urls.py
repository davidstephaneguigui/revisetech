from django.urls import include, path

from apps.core.views import space_home

urlpatterns = [
    path('home/', space_home, {'space': 'Régulateur'}, name='regulator_space_home'),
    path('review/', include('apps.regulation.review_urls')),
    path('publishing/', include('apps.regulation.publishing_urls')),
]