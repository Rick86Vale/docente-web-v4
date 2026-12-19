# indicadores/views.py
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, user_passes_test
from django.shortcuts import get_object_or_404, render

from usuarios.papeis import eh_administrador
from .services import indicadores_do_professor, resumo_professores, totais_do_sistema

so_administrador = user_passes_test(eh_administrador, login_url='login')


@login_required
@so_administrador
def dashboard_indicadores(request):
    """Gestão de Indicadores (Administrador): totais do sistema e lista de professores."""
    from .armazenamento import resumo
    return render(request, 'indicadores/dashboard.html', {
        'totais': totais_do_sistema(),
        'professores': resumo_professores(),
        'armazenamento': resumo(),
    })


@login_required
@so_administrador
def gestao_dados(request):
    """Gestão de dados do sistema: espaço de imagens e dados por disciplina, questionário, professor e usuário."""
    from .armazenamento import resumo
    dados = resumo(recalcular=request.GET.get('recalcular') == '1')
    maior_prof = max([p['total'] for p in dados['professores']] or [0])
    maior_disc = max([d['total'] for d in dados['disciplinas']] or [0])
    return render(request, 'indicadores/gestao_dados.html', {
        'a': dados, 'maior_prof': maior_prof, 'maior_disc': maior_disc,
        'usuarios': dados['usuarios'][:20], 'sem_uso': dados['sem_uso'][:15],
        'mostrar_sem_uso': request.GET.get('sem_uso') == '1',
    })


@login_required
@so_administrador
def indicadores_professor(request, uuid):
    """Indicadores de um professor específico (só leitura)."""
    from acesso.services import obter
    professor = get_object_or_404(get_user_model(), uuid=uuid, tipo_usuario='PROFESSOR')
    contexto = indicadores_do_professor(professor)
    lib = obter(professor)
    from .armazenamento import CATEGORIAS, do_professor
    espaco = do_professor(professor)
    contexto.update({
        'espaco': espaco,
        'espaco_cat': [(nome, ic, espaco['cat'].get(c, 0)) for c, nome, ic in CATEGORIAS if espaco and espaco['cat'].get(c)],
        'lib': lib, 'lib_situacao': lib.situacao(), 'lib_alerta': lib.alerta(), 'lib_dias_restantes': lib.dias_restantes(),
        'lib_dias_impedido': lib.dias_impedido(), 'lib_alunos_bloqueados': lib.alunos_bloqueados(),
        'lib_alunos_bloqueados_em': lib.alunos_bloqueados_em(), 'historico': lib.historico.select_related('feito_por')[:20],
    })
    return render(request, 'indicadores/professor.html', contexto)
