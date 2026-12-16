# Path: questoes/sala.py
"""Aplicação em sala de um Questionário Assíncrono.

O professor abre, na hora da aula, uma APLICAÇÃO do questionário: uma cópia com as mesmas questões,
valores, duração e liberação de revisão, aberta agora para as turmas escolhidas. O aluno responde pelo
fluxo normal (Questionários disponíveis → responder), com cronômetro, controle de saída da página,
correção, notas e estatísticas de sempre. O questionário de origem não muda: agendamento, turmas,
tentativas e notas dele continuam como estavam.

O painel acompanha a turma por polling (fetch a cada poucos segundos), sem WebSocket.
"""
import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from academico.models import Aluno, Turma

from .models import QuestaoQuestionario, Questionario, RespostaQuestao, TentativaQuestionario

JANELAS_MINUTOS = [15, 20, 30, 40, 50, 60, 90, 100, 120, 180]
PRORROGACAO_MINUTOS = 10
TOLERANCIA_ENVIO_MINUTOS = 2     # igual a views.TOLERANCIA_ENVIO


def eh_professor(user):
    return user.is_authenticated and getattr(user, 'tipo_usuario', None) == 'PROFESSOR'


so_professor = user_passes_test(eh_professor)


def janela_padrao(duracao):
    """Tempo que a aplicação fica aberta: a duração do questionário + 5 min de folga para todos
    entrarem; sem duração, 50 min (uma aula)."""
    alvo = (duracao + 5) if duracao else 50
    return next((j for j in JANELAS_MINUTOS if j >= alvo), JANELAS_MINUTOS[-1])


def aplicacao_aberta(questionario, agora=None):
    """Aplicação em sala deste questionário que ainda está aberta (a mais recente)."""
    agora = agora or timezone.now()
    return (questionario.aplicacoes_em_sala.filter(Q(data_fim__isnull=True) | Q(data_fim__gte=agora))
            .order_by('-data_criacao').first())


@login_required
@so_professor
def aplicar_em_sala(request, pk):
    """GET: escolhe turma(s) e por quanto tempo fica aberto. POST: cria a aplicação e abre o painel."""
    original = get_object_or_404(Questionario.objects.prefetch_related('turmas'), pk=pk, criador=request.user)
    if original.aplicacao_de_id:          # aplicar uma aplicação = aplicar o questionário de origem
        original = original.aplicacao_de
    itens = list(original.itens.select_related('questao').order_by('pk'))
    if not itens:
        messages.error(request, f'"{original.titulo}" não tem questões para aplicar.')
        return redirect('listar_questionarios')

    turmas = list(Turma.objects.filter(professor=request.user).order_by('-ano', 'nome'))
    ids_validos = {t.pk for t in turmas}
    do_original = {t.pk for t in original.turmas.all() if t.pk in ids_validos}
    janela = janela_padrao(original.duracao_minutos)
    turmas_marcadas = do_original

    if request.method == 'POST':
        turmas_ids = list(dict.fromkeys(int(t) for t in request.POST.getlist('turmas')
                                        if t.isdigit() and int(t) in ids_validos))
        txt = request.POST.get('janela', '')
        janela = int(txt) if txt.isdigit() and int(txt) in JANELAS_MINUTOS else janela
        if turmas_ids:
            agora = timezone.now()
            local = timezone.localtime(agora)
            sufixo = f" · em sala {local:%d/%m %H:%M}"
            with transaction.atomic():
                aplicacao = Questionario.objects.create(
                    titulo=original.titulo[:200 - len(sufixo)] + sufixo,
                    disciplina=original.disciplina,
                    criador=request.user,
                    duracao_minutos=original.duracao_minutos,
                    liberar_revisao=original.liberar_revisao,
                    data_inicio=agora,
                    data_fim=agora + datetime.timedelta(minutes=janela),
                    aplicacao_de=original,
                )
                QuestaoQuestionario.objects.bulk_create([
                    QuestaoQuestionario(questionario=aplicacao, questao_id=i.questao_id, nota=i.nota) for i in itens])
                aplicacao.turmas.set(turmas_ids)
            messages.success(request, "Questionário aberto para a turma. Os alunos já podem responder em "
                                      "Questionários disponíveis; acompanhe por aqui.")
            return redirect('painel_sala', pk=aplicacao.pk)
        messages.error(request, "Marque ao menos uma turma da aula.")
        turmas_marcadas = set()

    return render(request, 'questoes/aplicar_em_sala.html', {
        'questionario': original,
        'itens': itens,
        'nota_total': sum(i.nota for i in itens),
        'dissertativas': sum(1 for i in itens if i.questao.tipo == 'DISSERTATIVA'),
        'turmas': turmas,
        'turmas_marcadas': turmas_marcadas,
        'turmas_do_original': do_original,
        'janelas': JANELAS_MINUTOS,
        'janela': janela,
        'aberta': aplicacao_aberta(original),
        'restrito': original.excecoes_alunos.exists(),
    })


def _aplicacao_do_professor(request, pk):
    return get_object_or_404(Questionario.objects.select_related('aplicacao_de').prefetch_related('turmas'),
                             pk=pk, criador=request.user, aplicacao_de__isnull=False)


@login_required
@so_professor
def painel_sala(request, pk):
    aplicacao = _aplicacao_do_professor(request, pk)
    return render(request, 'questoes/painel_sala.html', {
        'aplicacao': aplicacao,
        'url_aluno': request.build_absolute_uri(reverse('listar_questionarios_aluno')),
        'prorrogacao': PRORROGACAO_MINUTOS,
        'tolerancia': TOLERANCIA_ENVIO_MINUTOS,
    })


@login_required
@so_professor
def api_sala(request, pk):
    """Estado da aplicação e de cada aluno das turmas: não iniciou, respondendo ou entregou."""
    aplicacao = _aplicacao_do_professor(request, pk)
    agora = timezone.now()
    tentativas = {t.aluno_id: t for t in (
        TentativaQuestionario.objects.filter(questionario=aplicacao, aluno__isnull=False)
        .select_related('questionario').annotate(n_infracoes=Count('infracoes', distinct=True)))}
    pendentes = dict(RespostaQuestao.objects.filter(
        tentativa__questionario=aplicacao, tentativa__finalizado=True,
        questao__tipo='DISSERTATIVA', corrigida=False).values_list('tentativa__aluno_id').annotate(n=Count('pk')))
    alunos = (Aluno.objects.filter(turmas__in=aplicacao.turmas.all()).distinct().select_related('user')
              .order_by('user__first_name', 'user__last_name', 'user__username'))

    linhas, contagem = [], {'nao_iniciou': 0, 'respondendo': 0, 'entregou': 0}
    for aluno in alunos:
        u = aluno.user
        t = tentativas.get(u.pk)
        linha = {'nome': u.get_full_name() or u.username, 'infracoes': 0, 'acessos': 0}
        if t is None:
            linha['estado'] = 'nao_iniciou'
        elif t.finalizado:
            linha.update(estado='entregou', nota=str(t.nota_obtida).replace('.', ','),
                         entregue=timezone.localtime(t.finalizado_em).strftime('%H:%M') if t.finalizado_em else '',
                         pendentes=pendentes.get(u.pk, 0),
                         url=reverse('visualizar_resposta_aluno', args=[aplicacao.pk, u.pk]))
        else:
            restantes = t.segundos_restantes(agora)
            linha.update(estado='respondendo', segundos_restantes=restantes)
        if t is not None:
            linha.update(infracoes=t.n_infracoes, acessos=t.tentativas_iniciadas)
        contagem[linha['estado']] += 1
        linhas.append(linha)

    situacao = aplicacao.situacao(agora)
    return JsonResponse({
        'situacao': situacao,
        'fecha_em': timezone.localtime(aplicacao.data_fim).strftime('%H:%M') if aplicacao.data_fim else '',
        'segundos_para_fechar': max(0, int((aplicacao.data_fim - agora).total_seconds())) if aplicacao.data_fim else None,
        'contagem': contagem,
        'total': len(linhas),
        'alunos': linhas,
        'revisao_liberada': aplicacao.liberar_revisao,
    })


@login_required
@so_professor
@require_POST
def encerrar_sala(request, pk):
    aplicacao = _aplicacao_do_professor(request, pk)
    if aplicacao.situacao() != 'encerrado':
        aplicacao.data_fim = timezone.now()
        aplicacao.save(update_fields=['data_fim'])
        messages.success(request, f"Questionário encerrado. Quem ainda estava respondendo tem até "
                                  f"{TOLERANCIA_ENVIO_MINUTOS} minutos para enviar.")
    return redirect('painel_sala', pk=aplicacao.pk)


@login_required
@so_professor
@require_POST
def prorrogar_sala(request, pk):
    """+10 min no fechamento (ou reabre por 10 min, se já estiver encerrada)."""
    aplicacao = _aplicacao_do_professor(request, pk)
    agora = timezone.now()
    base = max(aplicacao.data_fim or agora, agora)
    aplicacao.data_fim = base + datetime.timedelta(minutes=PRORROGACAO_MINUTOS)
    aplicacao.save(update_fields=['data_fim'])
    messages.success(request, f"Fechamento adiado para {timezone.localtime(aplicacao.data_fim):%H:%M}.")
    return redirect('painel_sala', pk=aplicacao.pk)
