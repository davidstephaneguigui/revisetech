from django.urls import path

from . import views

urlpatterns = [
    path('', views.contents_index, name='catalogue_index'),
    path('matiere/<int:subject_id>/',
        views.subject_detail,
        name='catalogue_subject',
    ),
    path('matiere/<int:subject_id>/chapitre/<int:chapter_id>/',
        views.chapter_detail,
        name='catalogue_chapter',
    ),
    path('matiere/<int:subject_id>/chapitre/<int:chapter_id>'
        '/sequence/<int:sequence_id>/',
        views.sequence_detail,
        name='catalogue_sequence',
    ),
    path('matiere/<int:subject_id>/chapitre/<int:chapter_id>'
        '/sequence/<int:sequence_id>/seance/<int:session_id>/',
        views.session_detail,
        name='catalogue_session',
    ),
]