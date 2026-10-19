# Path: provas/urls.py
from django.urls import path
from .views import gerenciamento, celular

urlpatterns = [
    # Gerenciamento e CRUD (em gerenciamento.py)
    path('', gerenciamento.listar_provas, name='listar_provas'),
    path('criar/', gerenciamento.criar_prova, name='criar_prova'),
    path('versao/<int:pk>/', gerenciamento.detalhe_versao_prova, name='detalhe_versao_prova'),
    path('prova/<int:pk>/editar/', gerenciamento.editar_prova, name='editar_prova'),
    path('prova/<int:pk>/excluir/', gerenciamento.excluir_prova, name='excluir_prova'),
    path('prova/<int:pk>/duplicar/', gerenciamento.duplicar_prova, name='duplicar_prova'),

    # Impressões e Variantes
    path('prova/<int:prova_pk>/imprimir-todas/', gerenciamento.imprimir_todas_versoes, name='imprimir_todas_versoes'),
    path('prova/<int:prova_pk>/gabarito/', gerenciamento.imprimir_gabarito, name='imprimir_gabarito'),
    path('prova/<int:prova_pk>/folha-resposta-generica/', gerenciamento.folha_resposta_generica, name='folha_resposta_generica'),

    # Correção via Celular (em celular.py)
    path('prova/<int:prova_pk>/corrigir-celular/', celular.corrigir_prova_celular, name='corrigir_prova_celular'),
]