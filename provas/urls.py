from django.urls import path
from . import views

app_name = 'provas'

urlpatterns = [
    path('', views.listar_provas, name='listar'),
    # Etapas: 1 configuração -> 2 questões -> 3 impressão
    path('nova/', views.criar_prova, name='criar'),
    path('<uuid:uuid>/configurar/', views.configurar_prova, name='configurar'),
    path('<uuid:uuid>/questoes/', views.escolher_questoes, name='questoes'),
    path('<uuid:uuid>/impressao/', views.opcoes_impressao, name='impressao'),
    path('<uuid:uuid>/', views.detalhe_prova, name='detalhe'),
    path('<uuid:uuid>/regerar/', views.regerar_prova, name='regerar'),
    path('<uuid:uuid>/impressao/folha/', views.configurar_impressao, name='configurar_impressao'),
    path('<uuid:uuid>/excluir/', views.excluir_prova, name='excluir'),
    path('<uuid:uuid>/gabarito/', views.gabarito_prova, name='gabarito'),
    path('<uuid:uuid>/itens/<int:item_id>/', views.acao_item, name='acao_item'),
    path('<uuid:uuid>/imprimir/', views.imprimir_todas, name='imprimir_todas'),
    path('versoes/<uuid:uuid>/imprimir/', views.imprimir_versao, name='imprimir'),
    path('versoes/<uuid:uuid>/ordem/', views.reordenar_versao, name='reordenar'),
    # Leitor de gabarito pelo celular (o QR Code da Folha de Resposta aponta para leitor/<código>/)
    path('leitor/', views.leitor, name='leitor'),
    path('leitor/<str:codigo>/', views.leitor, name='leitor_versao'),
    path('leitor/<str:codigo>/gabarito/', views.leitor_gabarito, name='leitor_gabarito'),
    path('leitor/<str:codigo>/salvar/', views.leitor_salvar, name='leitor_salvar'),
    path('<uuid:uuid>/correcoes/', views.correcoes_prova, name='correcoes'),
    path('<uuid:uuid>/correcoes/<int:correcao_id>/excluir/', views.excluir_correcao, name='excluir_correcao'),
]
