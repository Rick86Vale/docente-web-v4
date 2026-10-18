# Path: provas/urls.py
from django.urls import path
from . import views

urlpatterns = [
    path('', views.listar_provas, name='listar_provas'),
    path('criar/', views.criar_prova, name='criar_prova'),
    path('versao/<int:pk>/', views.detalhe_versao_prova, name='detalhe_versao_prova'),

    path('prova/<int:prova_pk>/imprimir-todas/', views.imprimir_todas_versoes, name='imprimir_todas_versoes'),

    path('prova/<int:prova_pk>/gabarito/', views.imprimir_gabarito, name='imprimir_gabarito'),

    path('prova/<int:prova_pk>/folha-resposta-generica/', views.folha_resposta_generica, name='folha_resposta_generica'),
]