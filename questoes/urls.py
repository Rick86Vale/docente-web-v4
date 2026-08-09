# Path: questoes/urls.py
from django.urls import path
from . import views

urlpatterns = [
    path('', views.listar_questoes, name='listar_questoes'),
    path('criar/', views.criar_questao, name='criar_questao'),
    path('editar/<int:pk>/', views.editar_questao, name='editar_questao'),
    path('excluir/<int:pk>/', views.excluir_questao, name='excluir_questao'),
]