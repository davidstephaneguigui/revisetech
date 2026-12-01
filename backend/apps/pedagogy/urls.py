from django.urls import path

from . import views

urlpatterns = [
    path('mes-contenus/', views.contents_index, name='contents_index'),
    path('matiere/<int:subject_id>/', views.subject_detail, name='subject_detail'),
    path('matiere/<int:subject_id>/chapitre/<int:chapter_id>/', views.chapter_detail, name='chapter_detail'),
    path('matiere/<int:subject_id>/chapitre/<int:chapter_id>/sequence/<int:sequence_id>/', views.sequence_detail, name='sequence_detail'),
    path(
        'matiere/<int:subject_id>/chapitre/<int:chapter_id>'
        '/sequence/<int:sequence_id>/seance/<int:session_id>/',
        views.session_detail,
        name='session_detail',
    ),

    # Anciennes adresses plates
    path('chapitre/<int:chapter_id>/', views.chapter_detail_legacy,
         name='chapter_detail_legacy'),
    path('sequence/<int:sequence_id>/', views.sequence_detail_legacy,
         name='sequence_detail_legacy'),
    path('seance/<int:session_id>/', views.session_detail_legacy, name='session_detail_legacy'),
    path('activite/<int:activity_id>/', views.activity_detail, name='activity_detail'),
    path('suggestion/<int:suggestion_id>/read/', views.mark_suggestion_read, name='mark_suggestion_read'),
]