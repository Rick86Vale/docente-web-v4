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
    path('<uuid:uuid>/gabarito/', views.gabarito_prova, name='gabarito'),
    path('<uuid:uuid>/itens/<int:item_id>/', views.acao_item, name='acao_item'),
    path('<uuid:uuid>/imprimir/', views.imprimir_todas, name='imprimir_todas'),
    path('versoes/<uuid:uuid>/imprimir/', views.imprimir_versao, name='imprimir'),
    path('versoes/<uuid:uuid>/ordem/', views.reordenar_versao, name='reordenar'),
    # Leitor de gabarito pelo celular (o QR Code da Folha de Resposta aponta para leitor/<código>/)
    path('correcoes/', views.todas_correcoes, name='todas_correcoes'),
    # Exclusão (com senha) e backups de provas excluídas
    path('backups/', views.backups_provas, name='backups'),
    path('backups/<int:backup_id>/baixar/', views.baixar_backup, name='baixar_backup'),
    path('backups/<int:backup_id>/restaurar/', views.restaurar_backup, name='restaurar_backup'),
    path('<uuid:uuid>/excluir/', views.excluir_prova, name='excluir'),
    # Consulta do gabarito pelo aluno: o professor marca a abertura; o link/QR Code sai no rodapé da prova
    path('<uuid:uuid>/liberar-gabarito/', views.liberar_gabarito, name='liberar_gabarito'),
    path('consulta/<str:codigo>/', views.consulta_gabarito, name='consulta_gabarito'),
    path('leitor/', views.leitor, name='leitor'),
    path('leitor/<str:codigo>/', views.leitor, name='leitor_versao'),
    path('leitor/<str:codigo>/gabarito/', views.leitor_gabarito, name='leitor_gabarito'),
    path('leitor/<str:codigo>/salvar/', views.leitor_salvar, name='leitor_salvar'),
    path('<uuid:uuid>/correcoes/', views.correcoes_prova, name='correcoes'),
    # Correção em lote (fotos ou PDF escaneado) e relatório da prova
    path('<uuid:uuid>/correcao-em-lote/', views.correcao_lote, name='correcao_lote'),
    path('<uuid:uuid>/correcao-em-lote/salvar/', views.correcao_lote_salvar, name='correcao_lote_salvar'),
    path('<uuid:uuid>/relatorio/', views.relatorio_prova, name='relatorio'),
    path('<uuid:uuid>/correcoes/<int:correcao_id>/excluir/', views.excluir_correcao, name='excluir_correcao'),
]
