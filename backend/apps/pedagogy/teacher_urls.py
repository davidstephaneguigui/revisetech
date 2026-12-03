from django.urls import path

from .views import teacher_navigation as views

urlpatterns = [
    path('', views.contents_index, name='teacher_catalogue_index'),
    path('matiere/<int:subject_id>/',
        views.subject_detail,
        name='teacher_catalogue_subject',
    ),
    path('matiere/<int:subject_id>/chapitre/<int:chapter_id>/',
        views.chapter_detail,
        name='teacher_catalogue_chapter',
    ),
    path('matiere/<int:subject_id>/chapitre/<int:chapter_id>/sequence/<int:sequence_id>/',
        views.sequence_detail,
        name='teacher_catalogue_sequence',
    ),
    path('matiere/<int:subject_id>/chapitre/<int:chapter_id>/sequence/<int:sequence_id>/affecter/',
        views.assign_sequence,
        name='teacher_catalogue_assign',
    ),
    path('matiere/<int:subject_id>/chapitre/<int:chapter_id>/sequence/<int:sequence_id>/seance/<int:session_id>/',
        views.session_detail,
        name='teacher_catalogue_session',
    ),
]