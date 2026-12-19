# indicadores/urls.py
from django.urls import path
from . import views

urlpatterns = [
    path('painel/', views.dashboard_indicadores, name='dashboard_indicadores'),
    path('dados/', views.gestao_dados, name='gestao_dados'),
    path('professores/<uuid:uuid>/', views.indicadores_professor, name='indicadores_professor'),
]
