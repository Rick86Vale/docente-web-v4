from django.urls import path
from . import views

urlpatterns = [
    path('bloqueado/', views.acesso_bloqueado, name='acesso_bloqueado'),
    path('professores/', views.painel_liberacoes, name='painel_liberacoes'),
    path('professores/<uuid:uuid>/acao/', views.acao_liberacao, name='acao_liberacao'),
]
