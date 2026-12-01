from django.urls import path

from . import views

urlpatterns = [
    # Anciennes adresses, renvoyées vers le catalogue
    path('mes-contenus/', views.contents_index_legacy),
    path('matiere/<int:subject_id>/', views.subject_detail_legacy),
    path('matiere/<int:subject_id>/chapitre/<int:chapter_id>/', views.chapter_detail_legacy,),
    path('matiere/<int:subject_id>/chapitre/<int:chapter_id>/sequence/<int:sequence_id>/', views.sequence_detail_legacy,),
    path('matiere/<int:subject_id>/chapitre/<int:chapter_id>/sequence/<int:sequence_id>/seance/<int:session_id>/', views.session_detail_legacy,),

    # Anciennes adresses plates, renvoyées directement
    path('chapitre/<int:chapter_id>/', views.chapter_detail_legacy),
    path('sequence/<int:sequence_id>/', views.sequence_detail_legacy),
    path('seance/<int:session_id>/', views.session_detail_legacy),
    path('activite/<int:activity_id>/', views.activity_detail, name='activity_detail'),
    path('suggestion/<int:suggestion_id>/read/', views.mark_suggestion_read, name='mark_suggestion_read'),
]