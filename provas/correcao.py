"""Correção da Folha de Resposta pelo celular: gabarito oficial de cada versão e cálculo da nota.

O leitor (static/js/provas-leitor.js + provas-omr.js) lê as bolinhas e mostra a nota na hora; ao salvar,
o servidor recalcula tudo aqui com o gabarito do banco (a nota exibida e a gravada seguem a mesma regra).

Regras
- Só as posições objetivas (múltipla escolha e Certo/Errado) valem nota; dissertativas ficam de fora
  (correção manual no caderno) e posições além do total da prova são ignoradas.
- Certo/Errado na folha: A = Certo, B = Errado.
- Cada objetiva vale nota_maxima / nº de objetivas. Duas ou mais bolinhas na mesma linha = anulada (zero).
"""
from decimal import ROUND_HALF_UP, Decimal

from . import geracao

LETRAS = 'ABCDE'
TIPO_CURTO = {'MULTIPLA_ESCOLHA': 'ME', 'CERTO_ERRADO': 'CE', 'DISSERTATIVA': 'D'}


def _indice_pela_letra(letra_correta):
    """Item sem questão (apagada do banco): usa a letra gravada na geração."""
    valor = (letra_correta or '').strip().upper()
    if valor in ('CERTO', 'ERRADO'):   # Certo/Errado: A = Certo, B = Errado
        return 0 if valor == 'CERTO' else 1
    return LETRAS.index(valor) if len(valor) == 1 and valor in LETRAS else None


def gabarito_versao(versao):
    """Gabarito oficial da versão, na ordem dela (questões e alternativas embaralhadas)."""
    questoes = []
    for item in geracao.montar_versao(versao):
        q = item.questao
        tipo = TIPO_CURTO.get(q.tipo, 'ME') if q else ('ME' if item.letra_correta else 'D')
        correta = None
        if tipo != 'D':
            if q is not None:
                correta = next((i for i, a in enumerate(item.alternativas_ordenadas) if a.correta), None)
            if correta is None:
                correta = _indice_pela_letra(item.letra_correta)
            if correta is not None and correta >= len(LETRAS):
                correta = None   # alternativa F em diante não cabe na folha: fica sem gabarito
        questoes.append({
            'n': item.posicao, 'tipo': tipo, 'correta': correta,
            'letra': LETRAS[correta] if correta is not None else '',
            'alternativas': (2 if tipo == 'CE' else min(len(LETRAS), len(item.alternativas_ordenadas) or len(LETRAS)))
            if tipo != 'D' else 0,
            'identificador': item.identificador_questao,
        })
    questoes.sort(key=lambda x: x['n'])
    return questoes


def objetivas(questoes):
    return [q for q in questoes if q['tipo'] != 'D' and q['correta'] is not None]


def normalizar_marcacoes(bruto, total):
    """Lista de strings com letras A-E (sem repetição, em ordem), uma por posição 1..total."""
    saida = []
    for i in range(total):
        valor = bruto[i] if isinstance(bruto, list) and i < len(bruto) else ''
        letras = {c for c in str(valor or '').upper() if c in LETRAS}
        saida.append(''.join(sorted(letras)))
    return saida


def calcular(questoes, marcacoes, nota_maxima=Decimal('10')):
    """Resultado da folha. marcacoes já normalizadas (uma string por posição, na ordem de `questoes`)."""
    validas = objetivas(questoes)
    nota_maxima = Decimal(str(nota_maxima))
    valor = (nota_maxima / len(validas)) if validas else Decimal('0')
    res = {'acertos': 0, 'erros': 0, 'brancos': 0, 'anuladas': 0, 'objetivas': len(validas), 'itens': []}
    for q, marcado in zip(questoes, marcacoes):
        if q['tipo'] == 'D' or q['correta'] is None:
            situacao = 'discursiva' if q['tipo'] == 'D' else 'sem_gabarito'
        elif not marcado:
            situacao = 'branco'
        elif len(marcado) > 1:
            situacao = 'anulada'
        elif marcado == LETRAS[q['correta']]:
            situacao = 'acerto'
        else:
            situacao = 'erro'
        if situacao in ('acerto', 'erro', 'branco', 'anulada'):
            res[situacao + 's'] += 1
        res['itens'].append({'n': q['n'], 'marcado': marcado, 'gabarito': q['letra'], 'situacao': situacao})
    res['nota'] = (valor * res['acertos']).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    res['nota_maxima'] = nota_maxima
    res['valor_questao'] = valor.quantize(Decimal('0.0001'))
    return res
