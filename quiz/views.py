# Path: quiz/views.py
"""Quiz ao vivo.

Atualização "ao vivo" por polling HTTP (fetch a cada poucos segundos): funciona com o
Gunicorn/Nginx atuais, sem WebSocket/Channels/Redis. Tudo o que vale ponto (tempo,
acerto, pontuação, fim da partida) é decidido no servidor.
"""
import random
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.db.models import F
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from academico.models import Aluno, Aula, Disciplina, Turma
from questoes.forms import rotulos_de_capitulos
from questoes.models import Questao

from .models import (BONUS_MAXIMO, PONTOS_ACERTO, TEMPO_REFERENCIA_SEM_LIMITE, TOLERANCIA_REDE,
                     ItemPartida, Participacao, PartidaQuiz, RespostaQuiz, calcular_pontos)

TIPOS_OBJETIVOS = ('MULTIPLA_ESCOLHA', 'CERTO_ERRADO')
TEMPOS_OPCOES = [10, 15, 20, 30, 45, 60, 90, 120]


def eh_professor(user):
    # Quiz ao vivo é do professor (a administração não acessa)
    return user.is_authenticated and getattr(user, 'tipo_usuario', None) == 'PROFESSOR'


def eh_aluno(user):
    return user.is_authenticated and getattr(user, 'tipo_usuario', None) == 'ALUNO'


so_professor = user_passes_test(eh_professor)
so_aluno = user_passes_test(eh_aluno)


# ==========================================================================
# Professor
# ==========================================================================

@login_required
@so_professor
def listar_partidas(request):
    partidas = (PartidaQuiz.objects.filter(criador=request.user)
                .select_related('disciplina').prefetch_related('turmas', 'itens', 'participacoes'))
    return render(request, 'quiz/professor_listar.html', {'partidas': partidas})


@login_required
@so_professor
def criar_partida(request):
    return _formulario_partida(request, None)


@login_required
@so_professor
def editar_partida(request, pk):
    partida = get_object_or_404(PartidaQuiz, pk=pk, criador=request.user)
    if partida.estado != PartidaQuiz.AGUARDANDO:
        messages.error(request, "Esta partida já foi liberada e não pode mais ser alterada.")
        return redirect('quiz:painel', pk=partida.pk)
    return _formulario_partida(request, partida)


def _formulario_partida(request, partida):
    """Criação/edição. Questões objetivas do próprio professor; filtros no navegador
    (disciplina, capítulo, código/texto) para a seleção nunca se perder."""
    disciplinas = list(Disciplina.objects.filter(professor=request.user).order_by('nome'))
    turmas = list(Turma.objects.filter(professor=request.user).order_by('-ano', 'nome'))
    erros = []

    if request.method == 'POST':
        titulo = (request.POST.get('titulo') or '').strip()[:200]
        ids = list(dict.fromkeys(i for i in request.POST.getlist('questoes') if i.isdigit()))
        validas = {q.pk: q for q in Questao.objects.filter(pk__in=ids, criador=request.user, tipo__in=TIPOS_OBJETIVOS)}
        ids = [int(i) for i in ids if int(i) in validas]
        ids_turmas_validas = {t.pk for t in turmas}
        turmas_ids = [int(t) for t in request.POST.getlist('turmas') if t.isdigit() and int(t) in ids_turmas_validas]
        tempo_txt = request.POST.get('tempo') or ''
        tempo = int(tempo_txt) if tempo_txt.isdigit() and int(tempo_txt) in TEMPOS_OPCOES else None

        if not titulo:
            erros.append("Informe o título da partida.")
        if not ids:
            erros.append("Selecione ao menos uma questão (múltipla escolha ou certo/errado).")
        if not turmas_ids:
            erros.append("Marque ao menos uma turma: só os alunos dessas turmas podem entrar na partida.")

        if not erros:
            disciplinas_das_questoes = {validas[i].disciplina_id for i in ids}
            with transaction.atomic():
                if partida is None:
                    partida = PartidaQuiz(criador=request.user)
                partida.titulo = titulo
                partida.tempo_por_questao = tempo
                partida.disciplina_id = disciplinas_das_questoes.pop() if len(disciplinas_das_questoes) == 1 else None
                partida.save()
                partida.turmas.set(turmas_ids)
                partida.itens.all().delete()
                ItemPartida.objects.bulk_create(
                    [ItemPartida(partida=partida, questao_id=q, ordem=n) for n, q in enumerate(ids)])
            messages.success(request, "Partida salva. Abra o painel ao vivo para receber os alunos e liberar a partida.")
            return redirect('quiz:painel', pk=partida.pk)
        for e in erros:
            messages.error(request, e)
        selecionadas, turmas_marcadas = ids, set(turmas_ids)
        valores = {'titulo': titulo, 'tempo': tempo}
    elif partida:
        selecionadas = list(partida.itens.values_list('questao_id', flat=True))
        turmas_marcadas = set(partida.turmas.values_list('pk', flat=True))
        valores = {'titulo': partida.titulo, 'tempo': partida.tempo_por_questao}
    else:
        selecionadas, turmas_marcadas, valores = [], set(), {'titulo': '', 'tempo': 30}

    questoes = list(Questao.objects.filter(criador=request.user, tipo__in=TIPOS_OBJETIVOS, disciplina__in=disciplinas)
                    .select_related('disciplina', 'aula').prefetch_related('alternativas')
                    .order_by('disciplina__nome', 'aula__ordem', 'identificador'))
    rotulos = rotulos_de_capitulos(Aula.objects.filter(disciplina__in=disciplinas).order_by('disciplina_id', 'ordem', 'pk'))
    for q in questoes:
        q.rotulo_capitulo = rotulos.get(q.aula_id, '') if q.aula_id else ''
    capitulos = sorted({(q.aula_id, q.disciplina_id, q.rotulo_capitulo) for q in questoes if q.aula_id},
                       key=lambda c: (c[1], c[2]))
    return render(request, 'quiz/form_partida.html', {
        'partida': partida,
        'disciplinas': disciplinas,
        'turmas': turmas,
        'questoes': questoes,
        'capitulos': capitulos,
        'selecionadas': selecionadas,
        'turmas_marcadas': turmas_marcadas,
        'valores': valores,
        'tempos': TEMPOS_OPCOES,
    })


@login_required
@so_professor
def painel_partida(request, pk):
    partida = get_object_or_404(PartidaQuiz.objects.prefetch_related('turmas'), pk=pk, criador=request.user)
    return render(request, 'quiz/painel.html', {
        'partida': partida,
        'url_aluno': request.build_absolute_uri(reverse('quiz:jogar', args=[partida.pk])),
    })


@login_required
@so_professor
def api_painel(request, pk):
    partida = get_object_or_404(PartidaQuiz, pk=pk, criador=request.user)
    total = partida.total_questoes
    classificacao = _classificacao(partida)
    linhas = [{
        'nome': p.aluno.get_full_name() or p.aluno.username,
        'respondidas': p.respondidas,
        'acertos': p.acertos,
        'pontos': p.pontos,
        'concluiu': p.concluiu_em is not None,
    } for p in classificacao]

    # Chamada: alunos das turmas da partida que já entraram e que ainda não entraram
    entraram_ids = {p.aluno_id for p in classificacao}
    nome = lambda u: u.get_full_name() or u.username
    da_turma = sorted({a.user for a in _alunos_da_partida(partida)}, key=lambda u: nome(u).casefold())
    return JsonResponse({
        'estado': partida.estado,
        'estado_texto': partida.get_estado_display(),
        'total_questoes': total,
        'participantes': linhas,
        'concluiram': sum(1 for l in linhas if l['concluiu']),
        'turma_total': len(da_turma),
        'na_sala': [nome(u) for u in da_turma if u.pk in entraram_ids],
        'faltam': [nome(u) for u in da_turma if u.pk not in entraram_ids],
        'url_ranking': reverse('quiz:ranking', args=[partida.pk]),
    })


def _alunos_da_partida(partida):
    """Alunos (perfil) de todas as turmas da partida, sem repetição."""
    return Aluno.objects.filter(turmas__in=partida.turmas.all()).select_related('user').distinct()


@login_required
@so_professor
@require_POST
def iniciar_partida(request, pk):
    partida = get_object_or_404(PartidaQuiz, pk=pk, criador=request.user)
    if partida.estado == PartidaQuiz.AGUARDANDO:
        partida.estado = PartidaQuiz.EM_ANDAMENTO
        partida.iniciada_em = timezone.now()
        partida.save(update_fields=['estado', 'iniciada_em'])
        messages.success(request, "Partida liberada! Os alunos já podem responder.")
    return redirect('quiz:painel', pk=partida.pk)


@login_required
@so_professor
@require_POST
def encerrar_partida(request, pk):
    partida = get_object_or_404(PartidaQuiz, pk=pk, criador=request.user)
    if partida.estado != PartidaQuiz.ENCERRADA:
        _encerrar(partida, 'PROFESSOR')
        messages.success(request, "Partida encerrada. Confira o ranking final.")
    return redirect('quiz:ranking', pk=partida.pk)


@login_required
@so_professor
@require_POST
def excluir_partida(request, pk):
    partida = get_object_or_404(PartidaQuiz, pk=pk, criador=request.user)
    titulo = partida.titulo
    partida.delete()
    messages.success(request, f'Partida "{titulo}" excluída.')
    return redirect('quiz:listar')


@login_required
@so_professor
@require_POST
def jogar_novamente(request, pk):
    """Nova partida com as mesmas questões, turmas e tempo (a anterior e seu ranking continuam)."""
    original = get_object_or_404(PartidaQuiz, pk=pk, criador=request.user)
    with transaction.atomic():
        nova = PartidaQuiz.objects.create(titulo=original.titulo, criador=request.user, disciplina=original.disciplina,
                                          tempo_por_questao=original.tempo_por_questao)
        nova.turmas.set(original.turmas.all())
        ItemPartida.objects.bulk_create([ItemPartida(partida=nova, questao_id=i.questao_id, ordem=i.ordem)
                                         for i in original.itens.all()])
    messages.success(request, "Nova partida criada com as mesmas questões. Aguarde os alunos e libere quando quiser.")
    return redirect('quiz:painel', pk=nova.pk)


# ==========================================================================
# Aluno
# ==========================================================================

def _partidas_do_aluno(user):
    return PartidaQuiz.objects.filter(turmas__alunos_na_turma__user=user).distinct()


@login_required
@so_aluno
def listar_partidas_aluno(request):
    partidas = (_partidas_do_aluno(request.user).select_related('disciplina', 'criador')
                .prefetch_related('itens'))
    minhas = {p.partida_id: p for p in Participacao.objects.filter(aluno=request.user)}
    ao_vivo, encerradas = [], []
    for p in partidas:
        p.minha = minhas.get(p.pk)
        if p.estado == PartidaQuiz.ENCERRADA:
            if p.minha:
                encerradas.append(p)
        else:
            ao_vivo.append(p)
    return render(request, 'quiz/aluno_listar.html', {'ao_vivo': ao_vivo, 'encerradas': encerradas})


@login_required
@so_aluno
def jogar(request, pk):
    partida = get_object_or_404(_partidas_do_aluno(request.user), pk=pk)
    if partida.estado == PartidaQuiz.ENCERRADA:
        return redirect('quiz:ranking', pk=partida.pk)
    Participacao.objects.get_or_create(partida=partida, aluno=request.user)   # entra na sala
    return render(request, 'quiz/jogar.html', {
        'partida': partida,
        'regra': {'acerto': PONTOS_ACERTO, 'bonus': BONUS_MAXIMO, 'ref': TEMPO_REFERENCIA_SEM_LIMITE},
    })


@login_required
@so_aluno
def api_estado(request, pk):
    """Estado da partida para o aluno. Durante o jogo, entrega a questão atual (e registra
    no servidor o momento da entrega, base do bônus de rapidez)."""
    partida = get_object_or_404(_partidas_do_aluno(request.user), pk=pk)
    participacao = Participacao.objects.filter(partida=partida, aluno=request.user).first()
    if not participacao:
        if partida.estado == PartidaQuiz.ENCERRADA:
            return JsonResponse({'estado': 'ENCERRADA', 'url_ranking': reverse('quiz:ranking', args=[partida.pk])})
        participacao = Participacao.objects.get_or_create(partida=partida, aluno=request.user)[0]

    base = {'estado': partida.estado, 'pontos': participacao.pontos, 'acertos': participacao.acertos,
            'total': partida.total_questoes}
    if partida.estado == PartidaQuiz.AGUARDANDO:
        base['participantes'] = partida.participacoes.count()
        return JsonResponse(base)
    if partida.estado == PartidaQuiz.ENCERRADA:
        base['url_ranking'] = reverse('quiz:ranking', args=[partida.pk])
        return JsonResponse(base)

    resposta = _questao_atual(partida, participacao)
    participacao.refresh_from_db()
    base.update(pontos=participacao.pontos, acertos=participacao.acertos)
    if resposta is None:   # terminou todas
        base['estado'] = 'CONCLUIU'
        partida.refresh_from_db()
        if partida.estado == PartidaQuiz.ENCERRADA:
            base['estado'] = 'ENCERRADA'
            base['url_ranking'] = reverse('quiz:ranking', args=[partida.pk])
        return JsonResponse(base)

    item, questao = resposta.item, resposta.item.questao
    alternativas = sorted(questao.alternativas.all(), key=lambda a: a.pk)
    random.Random(f"{participacao.pk}-{item.pk}").shuffle(alternativas)   # ordem própria do aluno, estável
    restantes = None
    if partida.tempo_por_questao:
        decorrido = (timezone.now() - resposta.exibida_em).total_seconds()
        restantes = max(0, round(partida.tempo_por_questao - decorrido, 1))
    base['questao'] = {
        'item': item.pk,
        'numero': item.ordem + 1,
        'tipo': questao.get_tipo_display(),
        'enunciado': questao.enunciado,
        'imagem': questao.imagem.url if questao.imagem else None,
        'alternativas': [{'id': a.pk, 'texto': a.texto or '', 'imagem': a.imagem.url if a.imagem else None}
                         for a in alternativas],
        'tempo_limite': partida.tempo_por_questao,
        'segundos_restantes': restantes,
    }
    return JsonResponse(base)


def _questao_atual(partida, participacao):
    """Primeira questão ainda não respondida. Questões com o tempo vencido (o aluno fechou a
    página, por exemplo) são fechadas como 'tempo esgotado'. None = terminou todas."""
    agora = timezone.now()
    respostas = {r.item_id: r for r in participacao.respostas.all()}
    for item in partida.itens.select_related('questao').prefetch_related('questao__alternativas'):
        r = respostas.get(item.pk)
        if r and r.respondida_em:
            continue
        if r is None:
            r, _ = RespostaQuiz.objects.get_or_create(participacao=participacao, item=item,
                                                      defaults={'exibida_em': agora})
        r.item = item
        limite = partida.tempo_por_questao
        if limite and (agora - r.exibida_em).total_seconds() > limite + TOLERANCIA_REDE:
            _registrar(partida, participacao, r, None, agora)
            continue
        return r
    _marcar_conclusao(partida, participacao)
    return None


def _registrar(partida, participacao, resposta, alternativa, agora):
    """Grava a resposta uma única vez (update condicional: um segundo envio não altera nada).
    Retorna True se gravou."""
    tempo_ms = int((agora - resposta.exibida_em).total_seconds() * 1000)
    limite = partida.tempo_por_questao
    esgotou = bool(limite and tempo_ms > (limite + TOLERANCIA_REDE) * 1000)
    if esgotou:
        alternativa = None
    correta = bool(alternativa and alternativa.correta)
    pontos = calcular_pontos(correta, tempo_ms, limite)
    with transaction.atomic():
        gravou = RespostaQuiz.objects.filter(pk=resposta.pk, respondida_em__isnull=True).update(
            alternativa=alternativa, respondida_em=agora, tempo_ms=tempo_ms,
            correta=correta, esgotou_tempo=esgotou or alternativa is None, pontos=pontos)
        if gravou:
            Participacao.objects.filter(pk=participacao.pk).update(
                pontos=F('pontos') + pontos, acertos=F('acertos') + int(correta),
                respondidas=F('respondidas') + 1, tempo_total_ms=F('tempo_total_ms') + tempo_ms)
    resposta.refresh_from_db()
    return bool(gravou)


def _marcar_conclusao(partida, participacao):
    if participacao.concluiu_em is None:
        Participacao.objects.filter(pk=participacao.pk, concluiu_em__isnull=True).update(concluiu_em=timezone.now())
    # Fim automático só quando TODOS os alunos das turmas da partida terminaram (não só os que já
    # entraram): assim quem chega atrasado ainda joga. Faltando alguém, o professor encerra.
    if partida.estado != PartidaQuiz.EM_ANDAMENTO:
        return
    alunos_ids = set(_alunos_da_partida(partida).values_list('user_id', flat=True))
    concluiram = set(partida.participacoes.filter(concluiu_em__isnull=False).values_list('aluno_id', flat=True))
    if alunos_ids and alunos_ids <= concluiram:
        _encerrar(partida, 'TODOS')


def _encerrar(partida, motivo):
    PartidaQuiz.objects.filter(pk=partida.pk).exclude(estado=PartidaQuiz.ENCERRADA).update(
        estado=PartidaQuiz.ENCERRADA, motivo_encerramento=motivo, encerrada_em=timezone.now())
    partida.refresh_from_db()


@login_required
@so_aluno
@require_POST
def api_responder(request, pk):
    partida = get_object_or_404(_partidas_do_aluno(request.user), pk=pk)
    participacao = get_object_or_404(Participacao, partida=partida, aluno=request.user)
    if partida.estado != PartidaQuiz.EM_ANDAMENTO:
        return JsonResponse({'erro': 'A partida não está em andamento.', 'estado': partida.estado}, status=409)
    item_id = request.POST.get('item', '')
    resposta = RespostaQuiz.objects.filter(participacao=participacao, item_id=item_id if item_id.isdigit() else 0) \
        .select_related('item__questao').first()
    if not resposta:
        return JsonResponse({'erro': 'Questão não encontrada.'}, status=404)
    if resposta.respondida_em:
        return JsonResponse({'erro': 'Esta questão já foi respondida.'}, status=409)

    alt_id = request.POST.get('alternativa', '')
    alternativas = list(resposta.item.questao.alternativas.all())
    alternativa = next((a for a in alternativas if str(a.pk) == alt_id), None)   # precisa ser desta questão
    if alt_id and alternativa is None:
        return JsonResponse({'erro': 'Alternativa inválida.'}, status=400)

    if not _registrar(partida, participacao, resposta, alternativa, timezone.now()):
        return JsonResponse({'erro': 'Esta questão já foi respondida.'}, status=409)
    participacao.refresh_from_db()
    correta = next((a for a in alternativas if a.correta), None)
    ultima = not partida.itens.filter(ordem__gt=resposta.item.ordem).exists()
    if ultima:
        _questao_atual(partida, participacao)   # marca conclusão / fim automático
    return JsonResponse({
        'correta': resposta.correta,
        'esgotou': resposta.esgotou_tempo,
        'pontos': resposta.pontos,
        'tempo': round((resposta.tempo_ms or 0) / 1000, 1),
        'alternativa_correta': correta.pk if correta else None,
        'total_pontos': participacao.pontos,
        'ultima': ultima,
    })


# ==========================================================================
# Ranking (professor dono ou aluno participante)
# ==========================================================================

def _classificacao(partida):
    return list(partida.participacoes.select_related('aluno')
                .order_by('-pontos', '-acertos', 'tempo_total_ms', 'aluno__first_name', 'aluno__username'))


@login_required
def ranking(request, pk):
    partida = get_object_or_404(PartidaQuiz.objects.select_related('disciplina'), pk=pk)
    eh_dono = partida.criador_id == request.user.pk
    participou = Participacao.objects.filter(partida=partida, aluno=request.user).exists()
    if not eh_dono and not participou:
        raise Http404
    if not eh_dono and partida.estado != PartidaQuiz.ENCERRADA:
        return redirect('quiz:jogar', pk=partida.pk)

    total = partida.total_questoes or 1
    classificacao = _classificacao(partida)
    for posicao, p in enumerate(classificacao, start=1):
        p.posicao = posicao
        p.nota = round(p.acertos / total * 10, 1)
        p.nome = p.aluno.get_full_name() or p.aluno.username
        p.sou_eu = p.aluno_id == request.user.pk
    podio = classificacao[:3]
    # ordem visual do pódio: 2º, 1º, 3º
    podio_visual = [p for i in (1, 0, 2) for p in podio[i:i + 1]]
    return render(request, 'quiz/ranking.html', {
        'partida': partida,
        'classificacao': classificacao,
        'podio': podio_visual,
        'eh_dono': eh_dono,
        'total_questoes': partida.total_questoes,
        'meu': next((p for p in classificacao if p.sou_eu), None),
    })
