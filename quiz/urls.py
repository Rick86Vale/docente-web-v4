# Path: quiz/urls.py
from django.urls import path

from . import views

app_name = 'quiz'

urlpatterns = [
    # Professor
    path('', views.listar_partidas, name='listar'),
    path('nova/', views.criar_partida, name='criar'),
    path('<partida:pk>/editar/', views.editar_partida, name='editar'),
    path('<partida:pk>/painel/', views.painel_partida, name='painel'),
    path('<partida:pk>/painel/estado/', views.api_painel, name='api_painel'),
    path('<partida:pk>/iniciar/', views.iniciar_partida, name='iniciar'),
    path('<partida:pk>/encerrar/', views.encerrar_partida, name='encerrar'),
    path('<partida:pk>/excluir/', views.excluir_partida, name='excluir'),
    path('<partida:pk>/jogar-novamente/', views.jogar_novamente, name='jogar_novamente'),

    # Aluno
    path('ao-vivo/', views.listar_partidas_aluno, name='aluno'),
    path('<partida:pk>/jogar/', views.jogar, name='jogar'),
    path('<partida:pk>/jogar/estado/', views.api_estado, name='api_estado'),
    path('<partida:pk>/jogar/responder/', views.api_responder, name='api_responder'),

    # Ambos
    path('<partida:pk>/ranking/', views.ranking, name='ranking'),
]
