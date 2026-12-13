from django.urls import path
from . import views

app_name = 'provas'

urlpatterns = [
    path('', views.listar_provas, name='listar'),
    path('nova/', views.criar_prova, name='criar'),
    path('<uuid:uuid>/', views.detalhe_prova, name='detalhe'),
    path('<uuid:uuid>/regerar/', views.regerar_prova, name='regerar'),
    path('<uuid:uuid>/excluir/', views.excluir_prova, name='excluir'),
    path('<uuid:uuid>/gabarito/', views.gabarito_prova, name='gabarito'),
    path('<uuid:uuid>/itens/<int:item_id>/', views.acao_item, name='acao_item'),
    path('<uuid:uuid>/imprimir/', views.imprimir_todas, name='imprimir_todas'),
    path('versoes/<uuid:uuid>/imprimir/', views.imprimir_versao, name='imprimir'),
    path('versoes/<uuid:uuid>/ordem/', views.reordenar_versao, name='reordenar'),
]
