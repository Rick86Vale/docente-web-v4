# Path: questoes/urls.py
from django.urls import path
from . import sala, views

urlpatterns = [
    # ==========================================
    # SEÇÃO 1: GERENCIAMENTO DE QUESTÕES (PROFESSOR)
    # ==========================================
    path('', views.listar_questoes, name='listar_questoes'),
    path('nova/', views.criar_questao, name='criar_questao'),
    path('<questao:pk>/editar/', views.editar_questao, name='editar_questao'),
    path('<questao:pk>/excluir/', views.excluir_questao, name='excluir_questao'),
    path('<questao:pk>/gerar-variacao/', views.gerar_variacao_questao, name='gerar_variacao_questao'),
    path('painel/', views.dashboard_questoes, name='dashboard_questoes'),
    path('importar-csv/', views.importar_questoes_csv, name='importar_questoes_csv'),
    path('exportar-csv/', views.exportar_questoes_csv, name='exportar_questoes_csv'),


    # ==========================================
    # SEÇÃO 2: GERENCIAMENTO DE QUESTIONÁRIOS (PROFESSOR)
    # ==========================================
    path('questionarios/novo/', views.criar_questionario, name='criar_questionario'),
    path('questionarios/', views.listar_questionarios, name='listar_questionarios'),
    path('questionarios/<questionario:pk>/', views.detalhe_questionario, name='detalhe_questionario'),
    path('questionarios/<questionario:pk>/excluir/', views.excluir_questionario, name='excluir_questionario'),
    path('questionarios/<questionario:pk>/clonar/', views.clonar_questionario, name='clonar_questionario'),
    path('questionarios/<questionario:pk>/questoes/<questao:questao_pk>/remover/', views.remover_questao_questionario, name='remover_questao_questionario'),
    path('questionarios/<questionario:pk>/fechar/', views.fechar_questionario, name='fechar_questionario'),
    path('questionarios/<questionario:pk>/revisao/', views.alternar_revisao_questionario, name='alternar_revisao_questionario'),
    path('questionarios/<questionario:pk>/aplicar-em-sala/', sala.aplicar_em_sala, name='aplicar_em_sala'),
    path('questionarios/<questionario:pk>/sala/', sala.painel_sala, name='painel_sala'),
    path('questionarios/<questionario:pk>/sala/estado/', sala.api_sala, name='api_sala'),
    path('questionarios/<questionario:pk>/sala/encerrar/', sala.encerrar_sala, name='encerrar_sala'),
    path('questionarios/<questionario:pk>/sala/prorrogar/', sala.prorrogar_sala, name='prorrogar_sala'),
    path('questionarios/<questionario:pk>/visualizar/', views.visualizar_questionario_completo, name='visualizar_questionario_completo'),
    path('questionarios/<questionario:pk>/visao-aluno/', views.visualizar_questionario_aluno, name='visualizar_questionario_aluno'),
    path('questionarios/<questionario:pk>/publico/', views.configurar_publico_questionario, name='configurar_publico_questionario'),

    # Relatórios, Notas e Liberações (Professor)
    path('questionarios/<questionario:pk>/notas/', views.notas_questionario, name='notas_questionario'),
    path('questionarios/<questionario:pk>/notas/csv/', views.exportar_notas_csv, name='exportar_notas_csv'),
    path('questionarios/<questionario:pk>/estatisticas/', views.estatisticas_questionario, name='estatisticas_questionario'),
    path('questionarios/<questionario:pk>/estatisticas/pdf/', views.exportar_estatisticas_pdf, name='exportar_estatisticas_pdf'),
    path('questionarios/<questionario:questionario_pk>/respostas/<usuario:aluno_user_id>/', views.visualizar_resposta_aluno, name='visualizar_resposta_aluno'),      
    path('questionarios/<questionario:questionario_pk>/respostas/<usuario:aluno_user_id>/liberar/', views.liberar_tentativa_aluno, name='liberar_tentativa_aluno'),
    path('questionarios/<questionario:questionario_pk>/respostas/<usuario:aluno_user_id>/corrigir/<questao:questao_pk>/', views.corrigir_dissertativa, name='corrigir_dissertativa'),
    # Respondentes pelo link (sem cadastro)
    path('questionarios/<questionario:pk>/link/novo/', views.gerar_novo_link_questionario, name='gerar_novo_link_questionario'),
    path('questionarios/<questionario:questionario_pk>/link/respostas/<uuid:tentativa_uuid>/', views.visualizar_resposta_visitante, name='visualizar_resposta_visitante'),
    path('questionarios/<questionario:questionario_pk>/link/respostas/<uuid:tentativa_uuid>/corrigir/<questao:questao_pk>/', views.corrigir_dissertativa_visitante, name='corrigir_dissertativa_visitante'),


    # ==========================================
    # SEÇÃO 3: QUESTIONÁRIOS E AVALIAÇÕES (ALUNO)
    # ==========================================
    path('questionarios/disponiveis/', views.listar_questionarios_aluno, name='listar_questionarios_aluno'),
    path('questionarios/<questionario:pk>/responder/', views.responder_questionario, name='responder_questionario'),
    path('questionarios/<questionario:pk>/revisar/', views.revisar_questionario, name='revisar_questionario'),
    path('questionarios/<questionario:pk>/resultado/', views.resultado_questionario, name='resultado_questionario'),
    path('questionarios/<questionario:pk>/infracao/', views.registrar_infracao_questionario, name='registrar_infracao_questionario'),


    # ==========================================
    # SEÇÃO 4: QUIZ
    # ==========================================
    path('aulas/<aula:aula_id>/quiz/', views.configurar_quiz, name='configurar_quiz'),
    path('quiz/<quiz:quiz_pk>/responder/', views.responder_quiz, name='responder_quiz'),
    path('quiz/<quiz:quiz_pk>/excluir/', views.excluir_quiz, name='excluir_quiz'),   
    path('quiz/<quiz:quiz_pk>/feedback/', views.quiz_feedback, name='quiz_feedback'),
]