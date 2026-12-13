# acesso/views.py
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, user_passes_test
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from academico.models import Aluno
from usuarios.papeis import eh_administrador
from .models import DIAS_CARENCIA_ALUNOS, LiberacaoProfessor as L
from . import services

so_administrador = user_passes_test(eh_administrador, login_url='login')


@login_required
def acesso_bloqueado(request):
    """Tela do professor sem liberação ou com o prazo vencido."""
    user = request.user
    if user.tipo_usuario != 'PROFESSOR' or eh_administrador(user):
        return redirect('index')
    lib = services.obter(user)
    if lib.liberado():
        return redirect('index')
    return render(request, 'acesso/bloqueado.html', {
        'lib': lib, 'situacao': lib.situacao(), 'carencia': DIAS_CARENCIA_ALUNOS,
        'alunos_bloqueados_em': lib.alunos_bloqueados_em(), 'alunos_bloqueados': lib.alunos_bloqueados(),
        'tem_alunos': Aluno.objects.filter(turmas__professor=user).exists(),
    })


FILTROS = [('todos', 'Todos'), ('alerta', 'Vencendo'), ('ativo', 'Liberados'), ('aguardando', 'Teste sem uso'),
           ('sem_acesso', 'Bloqueados')]


@login_required
@so_administrador
def painel_liberacoes(request):
    linhas = services.painel()
    filtro = request.GET.get('filtro', 'todos')
    contagem = {
        'todos': len(linhas),
        'alerta': sum(1 for l in linhas if l['alerta']),
        'ativo': sum(1 for l in linhas if l['situacao'] == 'ativo'),
        'aguardando': sum(1 for l in linhas if l['situacao'] == 'aguardando'),
        'sem_acesso': sum(1 for l in linhas if l['situacao'] in ('expirado', 'bloqueado', 'nao_liberado')),
    }
    if filtro == 'alerta':
        linhas = sorted((l for l in linhas if l['alerta']), key=lambda l: l['lib'].expira_em)
    elif filtro == 'sem_acesso':
        linhas = [l for l in linhas if l['situacao'] in ('expirado', 'bloqueado', 'nao_liberado')]
    elif filtro in ('ativo', 'aguardando'):
        linhas = [l for l in linhas if l['situacao'] == filtro]
    return render(request, 'acesso/painel.html', {
        'linhas': linhas, 'filtro': filtro, 'filtros': [(c, r, contagem[c]) for c, r in FILTROS],
        'modalidades': [(c, r) for c, r in L.MODALIDADES if c in L.DURACAO], 'carencia': DIAS_CARENCIA_ALUNOS,
    })


@login_required
@so_administrador
@require_POST
def acao_liberacao(request, uuid):
    professor = get_object_or_404(get_user_model(), uuid=uuid, tipo_usuario='PROFESSOR')
    acao = request.POST.get('acao')
    observacao = (request.POST.get('observacao') or '').strip()[:255]
    nome = professor.get_full_name() or professor.username
    try:
        if acao == 'liberar':
            lib = services.liberar(professor, request.POST.get('modalidade'), por=request.user, observacao=observacao)
            if lib.modalidade == L.TESTE:
                messages.success(request, f"{nome}: teste liberado. Os 15 dias começam a contar no primeiro acesso.")
            else:
                messages.success(request, f"{nome}: acesso {lib.nome_modalidade.lower()} liberado até "
                                          f"{timezone.localtime(lib.expira_em):%d/%m/%Y} às 23:59.")
        elif acao == 'renovar':
            lib = services.renovar(professor, por=request.user, observacao=observacao)
            messages.success(request, f"{nome}: renovado até {timezone.localtime(lib.expira_em):%d/%m/%Y} às 23:59.")
        elif acao == 'bloquear':
            services.bloquear(professor, por=request.user, observacao=observacao)
            messages.warning(request, f"{nome}: acesso bloqueado.")
        else:
            messages.error(request, "Ação desconhecida.")
    except ValueError as erro:
        messages.error(request, str(erro))
    voltar = request.POST.get('next')
    if voltar and url_has_allowed_host_and_scheme(voltar, allowed_hosts={request.get_host()}):
        return redirect(voltar)
    return redirect('painel_liberacoes')
