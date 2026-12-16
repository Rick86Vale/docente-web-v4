# Path: registro_notas/urls.py
from django.urls import path

from . import views

app_name = 'registro_notas'

urlpatterns = [
    path('', views.painel, name='painel'),
    path('minhas/', views.minhas_notas, name='minhas_notas'),
    path('<registro:pk>/', views.registro, name='registro'),
    path('<registro:pk>/relatorio/', views.relatorio, name='relatorio'),
    path('<registro:pk>/configurar/', views.configurar, name='configurar'),
    path('<registro:pk>/excluir/', views.excluir_registro, name='excluir'),
    path('<registro:pk>/alunos/adicionar/', views.adicionar_aluno, name='adicionar_aluno'),
    path('<registro:pk>/atividades/nova/', views.atividade_form, name='atividade_nova'),
    path('<registro:pk>/atividades/<atividade:atividade_pk>/', views.atividade_form, name='atividade_editar'),
    path('<registro:pk>/atividades/<atividade:atividade_pk>/media/', views.alternar_media, name='alternar_media'),
    path('<registro:pk>/atividades/<atividade:atividade_pk>/excluir/', views.atividade_excluir, name='atividade_excluir'),
]
