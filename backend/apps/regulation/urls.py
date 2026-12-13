from django.urls import include, path
from django.views.generic import RedirectView

from apps.core.views import space_home

urlpatterns = [
    path('', space_home, {'space': 'Régulateur'}, name='regulator_space_home'),
    path(
        'home/',
        RedirectView.as_view(pattern_name='regulator_space_home'),
        name='regulator_home_legacy',
    ),
    path('review/', include('apps.regulation.review_urls')),
    path('publishing/', include('apps.regulation.publishing_urls')),
]