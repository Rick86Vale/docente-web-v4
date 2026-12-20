"""Relatório da prova a partir das folhas corrigidas (celular ou lote): turma, alunos e cada questão.

As versões embaralham questões e alternativas; aqui tudo volta para a questão do banco e para a ordem
original das alternativas (A, B, C... como a questão foi cadastrada), para somar as versões.

Indicadores por questão (só objetivas com gabarito):
- índice de acerto (p): acertos / folhas que tinham a questão;
- discriminação (D): p do grupo de cima (27% maiores notas) − p do grupo de baixo (27% menores);
  só com pelo menos MIN_DISCRIMINACAO folhas;
- marcações por alternativa (original), brancos e anuladas (duas ou mais marcas).
"""
import statistics
from decimal import ROUND_HALF_UP, Decimal

from django.utils.html import strip_tags

from . import correcao, geracao
from .models import CorrecaoFolha

LETRAS = correcao.LETRAS
MIN_ALERTAS = 5            # folhas mínimas para sinalizar questão fácil/difícil
MIN_DISCRIMINACAO = 10     # folhas mínimas para calcular a discriminação
GRUPO = 0.27               # grupos de cima e de baixo (padrão da análise de itens)


def _q(valor, casas='0.01'):
    return Decimal(str(valor)).quantize(Decimal(casas), rounding=ROUND_HALF_UP)


def _situacao(questao, marcado):
    if questao['tipo'] == 'D' or questao['correta'] is None:
        return None
    if not marcado:
        return 'branco'
    if len(marcado) > 1:
        return 'anulada'
    return 'acerto' if marcado == LETRAS[questao['correta']] else 'erro'


def _mapa_versao(versao):
    """Por posição: a chave da questão, o gabarito e a letra original de cada alternativa desta versão."""
    gabarito = {q['n']: q for q in correcao.gabarito_versao(versao)}
    mapa = {}
    for item in geracao.montar_versao(versao):
        q = item.questao
        g = gabarito.get(item.posicao)
        if g is None:
            continue
        chave = f'q{q.pk}' if q is not None else f'id:{item.identificador_questao or versao.codigo + "-" + str(item.posicao)}'
        if q is not None and item.alternativas_ordenadas:
            originais = sorted(q.alternativas.all(), key=lambda a: a.pk)   # ordem de cadastro
            pos_original = {a.pk: i for i, a in enumerate(originais)}
            letra_original = [LETRAS[pos_original[a.pk]] if pos_original.get(a.pk, 9) < len(LETRAS) else '?'
                              for a in item.alternativas_ordenadas]
            n_alt = min(len(LETRAS), len(originais))
            if g['tipo'] == 'CE':
                rotulos = [(strip_tags(a.texto or '').strip()[:20].capitalize() or padrao)
                           for a, padrao in zip(originais, ('Certo', 'Errado'))]
            else:
                rotulos = list(LETRAS[:n_alt])
        else:
            letra_original = list(LETRAS)   # questão apagada do banco: fica na letra da versão
            n_alt = 2 if g['tipo'] == 'CE' else (g['alternativas'] or len(LETRAS))
            rotulos = ['Certo', 'Errado'] if g['tipo'] == 'CE' else list(LETRAS[:n_alt])
        mapa[item.posicao] = {'chave': chave, 'gabarito': g, 'questao': q, 'letra_original': letra_original,
                              'n_alt': len(rotulos), 'rotulos': rotulos, 'identificador': item.identificador_questao or (q.identificador if q else '')}
    return mapa


def analisar(prova):
    versoes = list(prova.versoes.all())
    mapas = {v.pk: _mapa_versao(v) for v in versoes}
    folhas = list(CorrecaoFolha.objects.filter(versao__prova=prova).select_related('versao')
                  .order_by('aluno', 'criada_em'))

    # ----- alunos e resumo da turma
    alunos = []
    for f in folhas:
        pct = (Decimal(f.nota) / Decimal(f.nota_maxima) * 100) if f.nota_maxima else Decimal('0')
        alunos.append({'folha': f, 'pct': _q(pct, '0.1')})
    pcts = [float(a['pct']) for a in alunos]
    notas = [float(f.nota) for f in folhas]
    resumo = None
    if folhas:
        resumo = {
            'folhas': len(folhas), 'media': _q(statistics.fmean(notas)), 'mediana': _q(statistics.median(notas)),
            'desvio': _q(statistics.pstdev(notas)) if len(notas) > 1 else _q(0),
            'maior': _q(max(notas)), 'menor': _q(min(notas)), 'media_pct': _q(statistics.fmean(pcts), '0.1'),
            'acima_60': sum(1 for p in pcts if p >= 60), 'nota_maxima': folhas[0].nota_maxima,
            'notas_maximas_diferentes': len({f.nota_maxima for f in folhas}) > 1,
        }
        faixas = [0] * 10
        for p in pcts:
            faixas[min(9, int(p // 10))] += 1
        maior = max(faixas) or 1
        resumo['faixas'] = [{'rotulo': f'{i * 10}–{i * 10 + 10 if i < 9 else 100}%', 'n': n,
                             'altura': round(n * 100 / maior)} for i, n in enumerate(faixas)]

    # Grupos de cima e de baixo (pela % da nota) para a discriminação
    cima, baixo = set(), set()
    if len(folhas) >= MIN_DISCRIMINACAO:
        ordem = sorted(range(len(folhas)), key=lambda i: pcts[i])
        k = max(1, round(len(folhas) * GRUPO))
        baixo, cima = {folhas[i].pk for i in ordem[:k]}, {folhas[i].pk for i in ordem[-k:]}

    # ----- questões
    questoes = {}
    for v in versoes:
        for pos, info in sorted(mapas[v.pk].items()):
            g = info['gabarito']
            if g['tipo'] == 'D' or g['correta'] is None:
                continue
            item = questoes.get(info['chave'])
            if item is None:
                q = info['questao']
                item = questoes[info['chave']] = {
                    'chave': info['chave'], 'identificador': info['identificador'], 'tipo': g['tipo'],
                    'enunciado': strip_tags(q.enunciado or '').strip() if q else '(questão removida do banco)',
                    'alternativas': info['rotulos'],
                    'correta': info['letra_original'][g['correta']] if g['correta'] < len(info['letra_original']) else '?',
                    'posicoes': [], 'n': 0, 'acertos': 0, 'erros': 0, 'brancos': 0, 'anuladas': 0,
                    'marcas': {}, 'cima': [0, 0], 'baixo': [0, 0], 'ordem': (v.numero, pos),
                }
            item['posicoes'].append((v.numero, pos))

    for f in folhas:
        mapa = mapas.get(f.versao_id, {})
        for pos, info in mapa.items():
            item = questoes.get(info['chave'])
            if item is None:
                continue
            marcado = f.marcacoes[pos - 1] if pos - 1 < len(f.marcacoes) else ''
            situacao = _situacao(info['gabarito'], marcado)
            if situacao is None:
                continue
            item['n'] += 1
            item[situacao + 's'] += 1
            if situacao in ('acerto', 'erro'):
                idx = LETRAS.index(marcado)
                original = info['letra_original'][idx] if idx < len(info['letra_original']) else '?'
                item['marcas'][original] = item['marcas'].get(original, 0) + 1
            for grupo, nome in ((cima, 'cima'), (baixo, 'baixo')):
                if f.pk in grupo:
                    item[nome][1] += 1
                    item[nome][0] += situacao == 'acerto'

    lista = sorted(questoes.values(), key=lambda x: x['ordem'])
    for numero, item in enumerate(lista, 1):
        item['numero'] = numero
        n = item['n']
        item['p'] = _q(item['acertos'] * 100 / n, '0.1') if n else None
        item['d'] = None
        if item['cima'][1] and item['baixo'][1]:
            item['d'] = _q(item['cima'][0] / item['cima'][1] - item['baixo'][0] / item['baixo'][1])
        # rótulo da letra original -> "Certo"/"Errado" no tipo Certo/Errado
        rotulos = dict(zip(LETRAS, item['alternativas']))
        item['correta_rotulo'] = rotulos.get(item['correta'], item['correta'])
        item['distribuicao'] = [{'letra': letra, 'rotulo': rotulos[letra], 'n': item['marcas'].get(letra, 0),
                                 'pct': round(item['marcas'].get(letra, 0) * 100 / n) if n else 0,
                                 'correta': letra == item['correta']} for letra in LETRAS[:len(item['alternativas'])]]
        item['alertas'] = alertas(item)
    return {'resumo': resumo, 'alunos': alunos, 'questoes': lista, 'versoes': versoes,
            'tem_discriminacao': len(folhas) >= MIN_DISCRIMINACAO, 'min_discriminacao': MIN_DISCRIMINACAO,
            'min_alertas': MIN_ALERTAS, 'com_alerta': sum(1 for q in lista if q['alertas'])}


def alertas(item):
    """Sinais para o professor revisar a questão (texto curto, nível)."""
    saida = []
    if item['n'] < MIN_ALERTAS:
        return saida
    p = float(item['p'])
    errado_mais = max((d for d in item['distribuicao'] if not d['correta']), key=lambda d: d['n'], default=None)
    if errado_mais and errado_mais['n'] > item['acertos']:
        saida.append(('perigo', f'Mais alunos marcaram {errado_mais["rotulo"]} do que a correta ({item["correta_rotulo"]}): '
                                'confira o gabarito e o enunciado.'))
    if item['d'] is not None and item['d'] < 0:
        saida.append(('perigo', 'Discriminação negativa: quem foi pior na prova acertou mais esta questão.'))
    elif item['d'] is not None and item['d'] < Decimal('0.2'):
        saida.append(('ambar', 'Pouco discriminativa: separa pouco quem domina o conteúdo de quem não domina.'))
    if p < 30:
        saida.append(('ambar', 'Muito difícil (menos de 30% de acerto).'))
    elif p > 90:
        saida.append(('info', 'Muito fácil (mais de 90% de acerto).'))
    if item['brancos'] * 100 / item['n'] >= 20:
        saida.append(('ambar', 'Muitos em branco (20% ou mais): talvez tenha faltado tempo ou conteúdo.'))
    return saida
