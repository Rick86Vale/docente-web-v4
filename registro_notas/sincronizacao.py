# Path: registro_notas/sincronizacao.py
"""Traz para o Registro de Notas, sem digitação, as notas dos questionários assíncronos e do quiz.

Roda sempre que o professor abre o registro e quando o aluno abre o próprio boletim (é idempotente).
Assim nada escapa: o quiz encerra partidas com .update() (sem sinais do Django) e a nota de um
questionário pode mudar depois, na correção das discursivas.

Regras
- Questionário: do professor, da disciplina do registro e atribuído à turma. A nota é a da tentativa
  entregue; a nota máxima é a soma dos valores das questões. Uma "aplicação em sala" soma-se ao
  questionário original (mesma atividade; vale a maior nota do aluno) quando o original também é
  desta turma; senão vira atividade própria.
- Quiz ao vivo: partidas encerradas do professor, da disciplina, atribuídas à turma (ou sem turma,
  quando algum aluno da turma jogou). Nota = acertos; nota máxima = nº de questões.
- Período: o que contém a data (fechamento do questionário / encerramento da partida) quando os
  períodos têm datas; senão, o período em andamento. Escolhido só na criação: se o professor
  mover a atividade, ela fica onde ele pôs.
- Notas automáticas são regravadas a cada sincronização; a de um aluno que não tem mais tentativa
  (tentativa reaberta/apagada) é removida.
- Período com as notas enviadas fica congelado: nada é criado, regravado ou removido nele até o
  professor reabrir pelo "Ajuste de notas".
"""
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from .models import Atividade, Nota


def _periodo_para(registro, momento, periodos):
    if momento:
        data = timezone.localtime(momento).date() if hasattr(momento, 'hour') else momento
        for p in periodos:
            if p.contem(data):
                return p
    atual = next((p for p in periodos if p.pk == registro.periodo_atual_id), None)
    return atual or periodos[0]


def _gravar_notas(atividade, notas_por_aluno):
    """notas_por_aluno: {aluno_id: Decimal}. Atualiza só o que mudou."""
    existentes = {n.aluno_id: n for n in atividade.notas.all()}
    for aluno_id, valor in notas_por_aluno.items():
        valor = Decimal(valor).quantize(Decimal('0.01'))
        n = existentes.get(aluno_id)
        if n is None:
            Nota.objects.create(atividade=atividade, aluno_id=aluno_id, valor=valor, automatica=True)
        elif n.valor != valor or not n.automatica:
            n.valor, n.automatica = valor, True
            n.save(update_fields=['valor', 'automatica', 'atualizada_em'])
    sobra = [aid for aid in existentes if aid not in notas_por_aluno]
    if sobra:
        atividade.notas.filter(aluno_id__in=sobra).delete()


def _atividade(registro, chave, defaults, atuais, periodos, momento):
    """get_or_create da atividade automática; mantém nome/valor em dia, sem mexer no período escolhido.
    Devolve (atividade, congelada); (None, True) quando ela cairia num período com as notas já enviadas."""
    a = atuais.get(chave)
    if a is None:
        periodo = _periodo_para(registro, momento, periodos)
        if periodo.enviado:
            return None, True
        a = Atividade.objects.create(registro=registro, periodo=periodo,
                                     contabilizar=registro.automaticas_entram_na_media, **defaults)
        atuais[chave] = a
        return a, False
    if a.periodo_id in _fechados(periodos):
        return a, True
    mudou = [c for c in ('titulo', 'nota_maxima', 'data') if getattr(a, c) != defaults[c]]
    for c in mudou:
        setattr(a, c, defaults[c])
    if mudou:
        a.save(update_fields=mudou)
    return a, False


def _fechados(periodos):
    return {p.pk for p in periodos if p.enviado}


def sincronizar(registro):
    """Cria/atualiza as atividades automáticas do registro. Devolve
    {'publico': {atividade_id: set(aluno_id)}, 'abertas': set(atividade_id)}:
      publico  = questionários restritos a alunos selecionados (para os demais: "não se aplica");
      abertas  = questionários ainda não encerrados (nota em branco ainda não conta zero)."""
    from academico.models import Aluno
    from questoes.models import Questionario, TentativaQuestionario
    from quiz.models import Participacao, PartidaQuiz

    periodos = list(registro.periodos.order_by('ordem'))
    if not periodos:
        return {'publico': {}, 'abertas': set()}
    alunos = dict(Aluno.objects.filter(turmas=registro.turma).values_list('user_id', 'pk'))
    publico, abertas = {}, set()
    abertos = registro.atividades.exclude(periodo__notas_enviadas_em__isnull=False)   # fora dos períodos enviados

    # ---------- Questionários assíncronos ----------
    if registro.importar_questionarios:
        qs = list(Questionario.objects.filter(criador=registro.professor, disciplina=registro.disciplina,
                                              turmas=registro.turma).distinct().prefetch_related('itens'))
        ids = {q.pk for q in qs}
        grupos = {}                               # questionário-chave -> [questionários que somam]
        for q in qs:
            chave = q.aplicacao_de_id if q.aplicacao_de_id in ids else q.pk
            grupos.setdefault(chave, []).append(q)
        por_pk = {q.pk: q for q in qs}
        atuais = {a.questionario_id: a for a in registro.atividades.filter(questionario__isnull=False)}
        tentativas = (TentativaQuestionario.objects
                      .filter(questionario__in=qs, finalizado=True, aluno_id__in=list(alunos))
                      .values_list('questionario_id', 'aluno_id', 'nota_obtida'))
        notas_q = {}
        for qid, uid, nota in tentativas:
            notas_q.setdefault(qid, {})
            atual = notas_q[qid].get(alunos[uid])
            notas_q[qid][alunos[uid]] = nota if atual is None else max(atual, nota)
        for chave, membros in grupos.items():
            base = por_pk[chave]
            momento = base.data_fim or base.data_inicio or base.data_criacao
            a, congelada = _atividade(registro, chave, {
                'titulo': base.titulo[:150], 'origem': Atividade.QUESTIONARIO, 'questionario': base,
                'nota_maxima': Decimal(base.nota_total or 0) or Decimal(10),
                'data': timezone.localtime(momento).date() if momento else None,
            }, atuais, periodos, momento)
            if a is None:
                continue
            notas = {}
            for m in membros:
                for aluno_id, nota in notas_q.get(m.pk, {}).items():
                    notas[aluno_id] = nota if aluno_id not in notas else max(notas[aluno_id], nota)
            if not congelada:
                _gravar_notas(a, notas)
            # Aberta enquanto algum questionário do grupo não encerrou (nota em branco ainda não é zero)
            if not all(m.situacao() == 'encerrado' for m in membros):
                abertas.add(a.pk)
            alvo = set(base.excecoes_alunos.filter(ativo=True).values_list('aluno_id', flat=True))
            if alvo:
                publico[a.pk] = alvo
        # Questionário que deixou de pertencer ao registro (trocou de turma/disciplina): sai do registro
        abertos.filter(origem=Atividade.QUESTIONARIO).exclude(questionario_id__in=list(grupos)).delete()
    else:
        abertos.filter(origem=Atividade.QUESTIONARIO).delete()

    # ---------- Quiz ao vivo ----------
    if registro.importar_quiz:
        partidas = list(PartidaQuiz.objects.filter(
            criador=registro.professor, disciplina=registro.disciplina, estado=PartidaQuiz.ENCERRADA)
            .filter(Q(turmas=registro.turma) | Q(turmas__isnull=True)).distinct())
        atuais = {a.partida_id: a for a in registro.atividades.filter(partida__isnull=False)}
        part = {}
        for pid, uid, acertos in (Participacao.objects.filter(partida__in=partidas, aluno_id__in=list(alunos))
                                  .values_list('partida_id', 'aluno_id', 'acertos')):
            part.setdefault(pid, {})[alunos[uid]] = Decimal(acertos)
        validas = []
        for p in partidas:
            total = p.itens.count()
            if not total or (p.pk not in part and p.pk not in atuais):
                continue                          # sem questões, ou sem ninguém desta turma
            validas.append(p.pk)
            momento = p.encerrada_em or p.criada_em
            a, congelada = _atividade(registro, p.pk, {
                'titulo': f"Quiz: {p.titulo}"[:150], 'origem': Atividade.QUIZ, 'partida': p,
                'nota_maxima': Decimal(total),
                'data': timezone.localtime(momento).date() if momento else None,
            }, atuais, periodos, momento)
            if a is not None and not congelada:
                _gravar_notas(a, part.get(p.pk, {}))
        abertos.filter(origem=Atividade.QUIZ).exclude(partida_id__in=validas).delete()
    else:
        abertos.filter(origem=Atividade.QUIZ).delete()

    return {'publico': publico, 'abertas': abertas}
