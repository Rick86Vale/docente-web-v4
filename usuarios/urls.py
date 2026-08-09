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
    exportar_backup_professor,
    importar_backup_professor,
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
    path('dashboard/', views.dashboard_aluno, name='dashboard'), # Rota aluno
    path('dashboard-professor/', views.dashboard_professor, name='dashboard_professor'), # Rota professor

    # Backup do Professor
    path('professor/backup/', exportar_backup_professor, name='exportar_backup_professor'),
    path('professor/importar-backup/', importar_backup_professor, name='importar_backup_professor'),

    #Usuários
    path('', include('django.contrib.auth.urls')), 
    path('perfil/', views.perfil_usuario, name='perfil_usuario'),
]