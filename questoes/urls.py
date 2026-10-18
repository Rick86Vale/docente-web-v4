# Path: questoes/urls.py
from django.urls import path
from . import views

urlpatterns = [
    # ==========================================
    # SEÇÃO 1: GERENCIAMENTO DE QUESTÕES (PROFESSOR)
    # ==========================================
    path('', views.listar_questoes, name='listar_questoes'),
    path('criar/', views.criar_questao, name='criar_questao'),
    path('editar/<int:pk>/', views.editar_questao, name='editar_questao'),
    path('excluir/<int:pk>/', views.excluir_questao, name='excluir_questao'),
    path('dashboard/', views.dashboard_questoes, name='dashboard_questoes'),
    path('importar-csv/', views.importar_questoes_csv, name='importar_questoes_csv'),
    path('exportar-csv/', views.exportar_questoes_csv, name='exportar_questoes_csv'),


    # ==========================================
    # SEÇÃO 2: GERENCIAMENTO DE QUESTIONÁRIOS (PROFESSOR)
    # ==========================================
    path('questionarios/criar/', views.criar_questionario, name='criar_questionario'),
    path('questionarios/', views.listar_questionarios, name='listar_questionarios'),
    path('questionarios/<int:pk>/', views.detalhe_questionario, name='detalhe_questionario'),
    path('questionarios/excluir/<int:pk>/', views.excluir_questionario, name='excluir_questionario'),
    path('questionarios/fechar/<int:pk>/', views.fechar_questionario, name='fechar_questionario'),
    path('questionarios/<int:pk>/visualizar/', views.visualizar_questionario_completo, name='visualizar_questionario_completo'),
    path('questionarios/<int:pk>/aluno/', views.visualizar_questionario_aluno, name='visualizar_questionario_aluno'),
    path('questionarios/<int:pk>/publico/', views.configurar_publico_questionario, name='configurar_publico_questionario'),

    # Relatórios, Notas e Liberações (Professor)
    path('questionarios/notas/<int:pk>/', views.notas_questionario, name='notas_questionario'),
    path('questionario/<int:questionario_pk>/aluno/<int:aluno_user_id>/visualizar/', views.visualizar_resposta_aluno, name='visualizar_resposta_aluno'),      
    path('questionarios/<int:questionario_pk>/liberar/<int:aluno_user_id>/', views.liberar_tentativa_aluno, name='liberar_tentativa_aluno'),


    # ==========================================
    # SEÇÃO 3: QUESTIONÁRIOS E AVALIAÇÕES (ALUNO)
    # ==========================================
    path('aluno/questionarios/', views.listar_questionarios_aluno, name='listar_questionarios_aluno'),
    path('aluno/questionarios/responder/<int:pk>/', views.responder_questionario, name='responder_questionario'),
    path('aluno/questionarios/revisar/<int:pk>/', views.revisar_questionario, name='revisar_questionario'),


    # ==========================================
    # SEÇÃO 4: QUIZ
    # ==========================================
    path('aula/<int:aula_id>/configurar-quiz/', views.configurar_quiz, name='configurar_quiz'),
    path('quiz/<int:quiz_pk>/responder/', views.responder_quiz, name='responder_quiz'),
    path('quiz/<int:quiz_pk>/excluir/', views.excluir_quiz, name='excluir_quiz'),   
    path('quiz/<int:quiz_pk>/feedback/', views.quiz_feedback, name='quiz_feedback'),
]