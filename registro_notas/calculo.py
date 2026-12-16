# Path: registro_notas/calculo.py
"""Médias do Registro de Notas (calculadas na hora, nunca gravadas).

Cada nota é levada para a escala do registro: valor / nota máxima da atividade × escala.
Média do período (a nota de prova sempre conta; só sai uma atividade/prova com "Entra na média" desmarcado):
  - "junto" (padrão): média ponderada (peso) de todas as atividades e provas do período;
  - "peso fixo": atividades × (100 − peso das provas)% + provas × peso das provas%
    (com só um dos dois lançado: ele mesmo); sem nenhuma nota: sem média.
Nota em branco:
  - "não se aplica" quando o questionário foi só para alunos selecionados e o aluno não está entre eles;
  - zero, se o registro manda contar zero e a atividade já fechou (questionário encerrado, partida do
    quiz encerrada, ou atividade manual que já tem alguma nota lançada);
  - senão, pendente (fora da média).
Consolidado: média simples das médias dos períodos que já têm média.
"""
from decimal import ROUND_HALF_UP, Decimal

from .models import Nota

DUAS_CASAS = Decimal('0.01')


def _q(valor):
    return None if valor is None else valor.quantize(DUAS_CASAS, rounding=ROUND_HALF_UP)


def _media_ponderada(pares):
    """pares: [(valor_na_escala, peso)]"""
    soma_pesos = sum(p for _, p in pares)
    if not pares or soma_pesos <= 0:
        return None
    return sum(v * p for v, p in pares) / soma_pesos


def calcular(registro, alunos, info=None):
    """alunos: lista de Aluno. info: retorno de sincronizacao.sincronizar (público e atividades abertas).

    Devolve {'periodos': [...], 'geral': [...]} pronto para os templates (listas, na ordem da tela)."""
    info = info or {}
    publico, abertas = info.get('publico', {}), info.get('abertas', set())
    escala = registro.escala or Decimal(10)
    peso_prova = Decimal(registro.peso_prova) / 100
    periodos = list(registro.periodos.order_by('ordem'))
    atividades = list(registro.atividades.select_related('questionario', 'partida'))
    ids_alunos = [a.pk for a in alunos]
    notas = {(n.atividade_id, n.aluno_id): n
             for n in Nota.objects.filter(atividade__registro=registro, aluno_id__in=ids_alunos)}
    com_notas = set(Nota.objects.filter(atividade__registro=registro).values_list('atividade_id', flat=True))

    def celula(atv, aluno):
        conta = atv.contabilizar
        c = {'atividade': atv, 'nota': None, 'valor': None, 'na_escala': None, 'situacao': 'pendente', 'conta': conta}
        alvo = publico.get(atv.pk)
        if alvo and aluno.pk not in alvo:
            c['situacao'] = 'na'
            return c
        n = notas.get((atv.pk, aluno.pk))
        if n is not None:
            c.update(nota=n, valor=n.valor, situacao='auto' if n.automatica else 'nota')
            if atv.nota_maxima and atv.nota_maxima > 0:
                c['na_escala'] = n.valor / atv.nota_maxima * escala
            return c
        fechada = atv.pk not in abertas and (atv.automatica or atv.pk in com_notas)
        if registro.ausente_conta_zero and fechada:
            c.update(situacao='zero', na_escala=Decimal(0))
        return c

    saida_periodos, medias_por_aluno = [], {a.pk: [] for a in alunos}
    for p in periodos:
        atvs = [a for a in atividades if a.periodo_id == p.pk]
        linhas = []
        for aluno in alunos:
            celulas = [celula(a, aluno) for a in atvs]
            pares_a = [(c['na_escala'], c['atividade'].peso) for c in celulas
                       if c['conta'] and c['na_escala'] is not None and not c['atividade'].e_prova]
            pares_p = [(c['na_escala'], c['atividade'].peso) for c in celulas
                       if c['conta'] and c['na_escala'] is not None and c['atividade'].e_prova]
            ma, mp = _media_ponderada(pares_a), _media_ponderada(pares_p)
            if not registro.prova_percentual:
                media = _media_ponderada(pares_a + pares_p)          # prova = mais uma nota, com o peso dela
            elif ma is not None and mp is not None:
                media = ma * (1 - peso_prova) + mp * peso_prova
            else:
                media = ma if ma is not None else mp
            linhas.append({'aluno': aluno, 'celulas': celulas, 'media_atividades': _q(ma),
                           'media_provas': _q(mp), 'media': _q(media)})
            medias_por_aluno[aluno.pk].append(_q(media))
        saida_periodos.append({
            'periodo': p, 'atividades': atvs, 'linhas': linhas,
            'tem_provas': any(a.e_prova for a in atvs),
        })

    geral = []
    for aluno in alunos:
        medias = medias_por_aluno[aluno.pk]
        validas = [m for m in medias if m is not None]
        geral.append({'aluno': aluno, 'medias': medias,
                      'final': _q(sum(validas) / len(validas)) if validas else None})
    return {'periodos': saida_periodos, 'geral': geral, 'escala': escala}
