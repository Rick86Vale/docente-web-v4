# Path: planos/urls.py
from django.urls import path

from . import views

app_name = 'planos'

urlpatterns = [
    path('', views.inicio, name='inicio'),
    path('como-usar/', views.ajuda, name='ajuda'),
    path('novo/', views.novo, name='novo'),
    path('configurar/', views.configurar, name='configurar'),
    path('periodo/', views.periodo, name='periodo'),
    path('calendario/', views.calendario, name='calendario'),
    path('biblioteca/', views.biblioteca, name='biblioteca'),
    path('biblioteca/reutilizar/', views.reutilizar, name='reutilizar'),
    path('bncc/', views.bncc, name='bncc'),
    path('bncc/buscar/', views.bncc_buscar, name='bncc_buscar'),
    path('compartilhado/<str:token>/', views.publico, name='publico'),
    path('<plano:pk>/', views.ver, name='ver'),
    path('<plano:pk>/editar/', views.editar, name='editar'),
    path('<plano:pk>/concluir/', views.concluir, name='concluir'),
    path('<plano:pk>/etapas/<int:etapa_id>/concluir/', views.concluir_etapa, name='concluir_etapa'),
    path('<plano:pk>/observacoes/', views.observacoes, name='observacoes'),
    path('<plano:pk>/assistente/', views.assistente_plano, name='assistente'),
    path('<plano:pk>/prompt/', views.prompt_plano, name='prompt'),
    path('<plano:pk>/mover/', views.mover, name='mover'),
    path('<plano:pk>/duplicar/', views.duplicar, name='duplicar'),
    path('<plano:pk>/compartilhar/', views.compartilhar, name='compartilhar'),
    path('<plano:pk>/imprimir/', views.imprimir, name='imprimir'),
    path('<plano:pk>/word/', views.word, name='word'),
    path('<plano:pk>/excluir/', views.excluir, name='excluir'),
]
