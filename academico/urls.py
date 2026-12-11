# Path: academico/urls.py
from django.urls import path
from .views import academico, admin, aluno, aulas, disciplinas, tutoriais, backup
from .views.alunos import listar_alunos_professor, importar_notas_csv, detalhe_aluno, redefinir_senha_aluno, excluir_aluno
from .views.aulas import upload_imagem_ajax

urlpatterns = [
    # ==========================================
    # SEÇÃO 0: INDEX
    # ==========================================
    path('', academico.index, name='index'),

    # ==========================================
    # SEÇÃO 1: ADMINISTRADOR
    # ==========================================
    path('gestao/painel/', admin.dashboard_administrativo, name='admin_dashboard'),
    path('gestao/turmas/<turma:turma_id>/excluir/', admin.excluir_turma_admin, name='excluir_turma_admin'),

    # ==========================================
    # SEÇÃO 2: INSTITUIÇÕES
    # ==========================================
    path('instituicoes/', academico.listar_instituicoes, name='listar_instituicoes'),
    path('instituicoes/nova/', academico.criar_instituicao, name='criar_instituicao'),
    path('instituicoes/<instituicao:pk>/editar/', academico.editar_instituicao, name='editar_instituicao'),
    path('instituicoes/<instituicao:pk>/excluir/', academico.excluir_instituicao, name='excluir_instituicao'),
    
    # ==========================================
    # SEÇÃO 3: TURMAS
    # ==========================================
    path('turmas/', academico.listar_turmas, name='listar_turmas'),
    path('turmas/nova/', academico.criar_turma, name='criar_turma'),
    path('turmas/<turma:pk>/editar/', academico.editar_turma, name='editar_turma'),
    path('turmas/<turma:pk>/excluir/', academico.excluir_turma, name='excluir_turma'),
    path('turmas/<turma:pk>/', academico.detalhes_turma, name='detalhes_turma'),
    path('turmas/<turma:turma_id>/alunos/', aluno.listar_alunos_turma, name='listar_alunos_turma'),
    path('minhas-turmas/', academico.listar_turmas_aluno, name='listar_turmas_aluno'),
    
    # ==========================================
    # SEÇÃO 4: ÁREAS DE CONHECIMENTO
    # ==========================================
    path('areas/', academico.listar_areas, name='listar_areas'),
    path('areas/nova/', academico.criar_area, name='criar_area'),
    path('areas/<area:pk>/editar/', academico.editar_area, name='editar_area'),
    path('areas/<area:pk>/excluir/', academico.excluir_area, name='excluir_area'),
    
    # ==========================================
    # SEÇÃO 5: DISCIPLINAS E GESTÃO DE CONTEÚDO
    # ==========================================
    path('disciplinas/', disciplinas.listar_disciplinas, name='listar_disciplinas'),
    path('disciplinas/nova/', disciplinas.criar_disciplina, name='criar_disciplina'),
    path('disciplinas/<disciplina:pk>/editar/', disciplinas.editar_disciplina, name='editar_disciplina'),
    path('disciplinas/<disciplina:pk>/excluir/', disciplinas.excluir_disciplina, name='excluir_disciplina'),
    path('disciplinas/<disciplina:pk>/', disciplinas.detalhes_disciplina, name='detalhes_disciplina'),
    path('disciplinas/<disciplina:disciplina_id>/exportar/', disciplinas.exportar_disciplina, name='exportar_disciplina'),
    path('disciplinas/importar/', disciplinas.importar_disciplina, name='importar_disciplina'),
    path('disciplinas/<disciplina:disciplina_pk>/exportar-zip/', disciplinas.exportar_disciplina_zip, name='exportar_disciplina_zip'),
    path('disciplinas/<disciplina:disciplina_pk>/apostila/', disciplinas.apostila_disciplina, name='apostila_disciplina'),
    path('disciplinas/<disciplina:disciplina_pk>/caderno-de-questoes/', disciplinas.caderno_questoes_disciplina, name='caderno_questoes_disciplina'),
    path('disciplinas/<disciplina:disciplina_id>/verificar-quizzes/', aulas.verificar_quizzes_disciplina, name='verificar_quizzes_disciplina'),

    # ==========================================
    # SEÇÃO 6: AULAS E RECURSOS
    # ==========================================
    path('disciplinas/<disciplina:disciplina_id>/aulas/', aulas.gerenciar_aulas, name='gerenciar_aulas'),
    path('disciplinas/<disciplina:disciplina_id>/aulas/nova/', aulas.criar_aula, name='criar_aula'),
    path('aulas/<aula:pk>/editar/', aulas.editar_aula, name='editar_aula'),
    path('aulas/<aula:aula_id>/alternar-publicacao/', aulas.alternar_publicacao, name='alternar_publicacao'),
    path('aulas/<aula:aula_id>/alternar-sempre-ultima/', aulas.alternar_sempre_ultima, name='alternar_sempre_ultima'),
    path('aulas/<aula:aula_id>/', aulas.visualizar_aula, name='visualizar_aula'),
    path('aulas/<aula:aula_id>/imprimir/', aulas.imprimir_aula, name='imprimir_aula'),
    path('aulas/nova/', aulas.selecionar_disciplina_para_aula, name='selecionar_disciplina_para_aula'),
    path('aulas/<aula:pk>/excluir/', aulas.excluir_aula, name='excluir_aula'),
    path('disciplinas/<disciplina:pk>/reordenar/', aulas.reordenar_aulas_template, name='reordenar_aulas_template'),
    path('disciplinas/<disciplina:pk>/reordenar/salvar/', aulas.reordenar_aulas_salvar, name='reordenar_aulas'),
    path('disciplinas/<disciplina:pk>/reordenar/confirmar/', aulas.reordenar_confirmacao, name='reordenar_confirmacao'),
    path('aulas/<aula:aula_id>/marcar-lida/', aulas.marcar_aula_lida, name='marcar_aula_lida'),
    
    # Comentários e Imagens (Ajax)
    path('midia/enviar-imagem/', upload_imagem_ajax, name='upload_imagem_ajax'),
    
    # Recursos da Aula
    path('aulas/<aula:aula_id>/recursos/', aulas.menu_recursos, name='menu_recursos'),
    path('aulas/<aula:aula_id>/videos/', aulas.gerenciar_videos, name='gerenciar_videos'),
    path('aulas/<aula:aula_id>/pdfs/', aulas.gerenciar_pdfs, name='gerenciar_pdfs'),
    path('aulas/<aula:aula_id>/links/', aulas.gerenciar_links, name='gerenciar_links'),
    path('disciplinas/<disciplina:disciplina_id>/videos/', aulas.listar_videos_disciplina, name='listar_videos_disciplina'),
    path('aulas/<aula:aula_id>/alternar-edicao/', aulas.alternar_conclusao_edicao_aula, name='alternar_conclusao_edicao_aula'),
    
    # Criação de Slides
    path('aulas/<aula:aula_id>/baixar-slides/', aulas.baixar_slides, name='baixar_slides'),
    path('aulas/<aula:aula_id>/editar-slide/', aulas.editar_conteudo_slide, name='editar_conteudo_slide'),

    # ==========================================
    # SEÇÃO 7: ALUNOS
    # ==========================================
    path('minhas-disciplinas/', aluno.ver_disciplinas_do_aluno, name='ver_disciplinas_aluno'),
    path('matricula/', aluno.matricular_aluno_manual, name='matricular_aluno_manual'),
    path('matricula/<turma:turma_id>/', aluno.matricular_aluno_manual, name='matricular_aluno'),
    path('turmas/<turma:turma_id>/alunos/<aluno:aluno_id>/remover/', aluno.remover_aluno_turma, name='remover_aluno_da_turma'),
    path('turmas/<turma:turma_id>/alunos/adicionar/', aluno.adicionar_aluno_turma, name='adicionar_aluno_turma'),
    path('turmas/<turma:turma_id>/alunos/importar-csv/', aluno.importar_alunos_turma_csv, name='importar_alunos_turma_csv'),
    path('turmas/<turma:turma_id>/alunos/modelo.csv', aluno.modelo_csv_alunos, name='modelo_csv_alunos'),
    path('turmas/<turma:turma_id>/alunos/<aluno:aluno_id>/progresso/', disciplinas.progresso_aluno_individual, name='progresso_aluno_individual'),
    path('alunos/', listar_alunos_professor, name='listar_alunos'),
    path('alunos/<aluno:pk>/', detalhe_aluno, name='detalhe_aluno'),
    path('alunos/<aluno:pk>/nova-senha/', redefinir_senha_aluno, name='redefinir_senha_aluno'),
    path('alunos/<aluno:pk>/excluir/', excluir_aluno, name='excluir_aluno'),
    path('alunos/notas/importar/', importar_notas_csv, name='importar_notas_csv'),

    # ==========================================
    # SEÇÃO 8: TUTORIAIS
    # ==========================================
    path('tutoriais/', tutoriais.listar_tutoriais, name='listar_tutoriais'),
    path('tutoriais/novo/', tutoriais.criar_tutorial, name='criar_tutorial'),
    path('tutoriais/guia-markdown/', tutoriais.guia_markdown, name='guia_markdown'),
    path('tutoriais/<tutorial:pk>/', tutoriais.detalhe_tutorial, name='detalhe_tutorial'),
    path('tutoriais/<tutorial:pk>/editar/', tutoriais.editar_tutorial, name='editar_tutorial'),
    path('tutoriais/<tutorial:pk>/conteudo/', tutoriais.editar_conteudo_tutorial, name='editar_conteudo_tutorial'),
    path('tutoriais/<tutorial:pk>/excluir/', tutoriais.excluir_tutorial, name='excluir_tutorial'),
    path('tutoriais/<tutorial:pk>/liberacao/', tutoriais.alternar_liberacao_tutorial, name='alternar_liberacao_tutorial'),

    # ==========================================
    # SEÇÃO 9: AVISOS E EVENTOS
    # ==========================================
    path('turmas/<turma:pk>/avisos/', disciplinas.listar_avisos, name='listar_avisos'),
    path('turmas/<turma:turma_pk>/avisos/novo/', disciplinas.criar_aviso, name='criar_aviso'),
    path('avisos/<aviso:pk>/editar/', disciplinas.editar_aviso, name='editar_aviso'),
    path('avisos/<aviso:pk>/excluir/', disciplinas.excluir_aviso, name='excluir_aviso'),
    path('turmas/<turma:turma_pk>/eventos/novo/', disciplinas.criar_evento, name='criar_evento'),
    path('eventos/<evento:pk>/editar/', disciplinas.editar_evento, name='editar_evento'),
    path('eventos/<evento:pk>/excluir/', disciplinas.excluir_evento, name='excluir_evento'),

    # ==========================================
    # SEÇÃO 10: BACKUP DO PROFESSOR
    # ==========================================
    path('backup/', backup.meu_painel_backup, name='meu_painel_backup'),
    path('backup/exportar/', backup.meu_exportar_backup_zip, name='meu_exportar_backup_zip'),
    path('backup/importar/', backup.meu_importar_backup_zip, name='meu_importar_backup_zip'),

    # ==========================================
    # SEÇÃO 11: GESTÃO DE IMAGENS (ADMIN)
    # ==========================================
    path('gestao/imagens/', admin.gerenciar_imagens, name='gerenciar_imagens'),
    path('gestao/imagens/<str:nome_imagem>/detalhes/', admin.detalhes_imagem, name='detalhes_imagem'),
    path('gestao/imagens/backup-zip/', admin.baixar_backup_imagens_zip, name='baixar_backup_imagens_zip'),
    path('gestao/imagens/importar/', admin.importar_imagens, name='importar_imagens'),
    path('gestao/imagens/pdf/', admin.gerar_pdf_detalhes_imagens, name='gerar_pdf_detalhes_imagens'),
    path('gestao/imagens/excluir/<str:nome_imagem>/', admin.excluir_imagem, name='excluir_imagem'),
    path('gestao/imagens/excluir-selecionadas/', admin.excluir_imagens_selecionadas, name='excluir_imagens_selecionadas'),
    path('gestao/imagens/excluir-tudo/', admin.excluir_tudo_nao_usado, name='excluir_tudo_nao_usado'),
]