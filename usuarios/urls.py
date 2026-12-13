# Path: usuarios/urls.py
from django.urls import path, include   
from . import views
from django.contrib.auth import views as auth_views 
from .views import (
    AlunoRegisterView, 
    ProfessorRegisterView, 
    RegistroSucessoView, 
    dashboard_aluno, 
    dashboard_professor, 
    CustomLoginView,
)

urlpatterns = [
    # Rotas de Registro
    path('registro/', AlunoRegisterView.as_view(), name='registro'),
    path('registro/sucesso/', RegistroSucessoView.as_view(), name='registro_sucesso'),
    path('professor/registro/', ProfessorRegisterView.as_view(), name='registro_professor'),
    
    # Login e Logout - Usando a sua CustomLoginView
    path('login/', CustomLoginView.as_view(), name='login'),
    path('logout/', auth_views.LogoutView.as_view(next_page='login'), name='logout'),
    
    # Dashboards
    path('painel/', views.dashboard_aluno, name='dashboard'), # Rota aluno
    path('painel-professor/', views.dashboard_professor, name='dashboard_professor'), # Rota professor

    #Usuários
    path('', include('django.contrib.auth.urls')), 
    path('perfil/', views.perfil_usuario, name='perfil'),

    # Administrador: cadastro de usuários (qualquer perfil)
    path('usuarios/novo/', views.cadastrar_usuario_admin, name='cadastrar_usuario_admin'),
]