# Path: core/urls.py 
from django.contrib import admin
from django.urls import path, re_path, include
from django.conf import settings
from django.conf.urls.static import static
from django.views.generic import RedirectView

from core.conversores import registrar as registrar_conversores
from core.views import em_construcao

# <turma:pk>, <disciplina:pk>, <aula:...> etc.: a URL mostra o UUID, a view recebe o ID interno
registrar_conversores()

urlpatterns = [
    # ==========================================
    # SEÇÃO 1: ADMINISTRAÇÃO E RAIZ
    # ==========================================
    path('admin/', admin.site.urls),

    # ==========================================
    # SEÇÃO 2: MÓDULOS DO SISTEMA
    # ==========================================
    # Conta do usuário: login, cadastro, painéis, perfil, senha
    path('conta/', include('usuarios.urls')),
    path('indicadores/', include('indicadores.urls')),
    # Liberação de acesso dos professores (admin) e tela de acesso bloqueado
    path('acesso/', include('acesso.urls')),
    path('questoes/', include('questoes.urls')),
    # Questionário por link para respondentes sem cadastro (público; só estas rotas, nada mais do sistema)
    path('q/', include('questoes.urls_publico')),
    # Quiz ao vivo (partidas gamificadas com as questões do banco)
    path('quiz/', include('quiz.urls')),
    # Módulo de provas em reconstrução: qualquer endereço /provas/... mostra o aviso
    path('provas/', em_construcao, name='provas_em_construcao'),
    re_path(r'^provas/.+$', em_construcao),
    # Mural de avisos do aluno em reformulação
    path('mural/', em_construcao, {'modulo': 'mural'}, name='mural_em_construcao'),
    # Área principal na raiz: /turmas/, /disciplinas/, /aulas/, /alunos/, ... ('' = início)
    path('', include('academico.urls')),

    # Endereços antigos mais usados (favoritos): redirecionam para os novos
    path('academico/', RedirectView.as_view(pattern_name='index', permanent=True)),
    path('usuarios/login/', RedirectView.as_view(pattern_name='login', permanent=True, query_string=True)),
]

# ==========================================
# SEÇÃO 3: CONFIGURAÇÃO DE MÍDIA (DEBUG)
# ==========================================
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)