"""Estatísticas de um questionário assíncrono para o professor (painel e PDF).

Tudo é calculado a partir do que está gravado no banco:
  - notas das tentativas (nota base = bruta, desconto das infrações, nota final);
  - respostas (alternativa escolhida, acerto, correção das dissertativas, tempo ativo na questão);
  - infrações (tipo e questão em que aconteceram).

Os "indícios" (chute, consulta externa etc.) são apenas sinais para a análise pedagógica do
professor: comparam o comportamento de cada respondente com o da própria turma e nunca
devem ser lidos como prova de cola.
"""
import re
import statistics
from collections import Counter, defaultdict

from django.utils import timezone

from .models import InfracaoQuestionario

# ---------------------------------------------------------------- limites usados nos indícios
RAPIDA_FRACAO_MEDIANA = 0.30     # resposta "muito rápida": abaixo de 30% da mediana da questão...
RAPIDA_MINIMO_S = 5              # ...ou abaixo de 5 s quando ainda não há mediana confiável
ACERTO_RAPIDO_FRACAO = 0.20      # acerto abaixo de 20% da mediana (e no máx. 4 s fora isso)
ACERTO_RAPIDO_MINIMO_S = 4
DEMORADA_FRACAO_MEDIANA = 1.5    # "demorou": acima de 1,5× a mediana da questão
MIN_AMOSTRA_MEDIANA = 3          # medianas só valem com pelo menos 3 tempos
MIN_TENTATIVAS_DISCRIMINACAO = 4
FRACAO_GRUPOS = 0.27             # grupos superior e inferior (27%), clássico na análise de itens
TOTAL_RAPIDO_FRACAO = 0.35       # concluiu abaixo de 35% da mediana do tempo total

LETRAS = 'ABCDEFGHIJ'


# ---------------------------------------------------------------- utilidades
def texto_simples(texto, limite=150):
    """Enunciado sem Markdown/HTML, numa linha, cortado em `limite` caracteres."""
    t = re.sub(r'```.*?```', ' [código] ', texto or '', flags=re.S)
    t = re.sub(r'!\[[^\]]*\]\([^)]*\)', ' [imagem] ', t)
    t = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', t)
    t = re.sub(r'<[^>]+>', ' ', t)
    t = re.sub(r'[#*_`>|]+', ' ', t)
    t = re.sub(r'\s+', ' ', t).strip()
    return t if len(t) <= limite else t[:limite - 1].rstrip() + '…'


def formatar_tempo(segundos):
    if segundos is None:
        return '—'
    s = int(round(segundos))
    if s < 60:
        return f'{s} s'
    h, resto = divmod(s, 3600)
    m, s = divmod(resto, 60)
    return f'{h} h {m:02d} min' if h else f'{m} min {s:02d} s'


def _media(v):
    return sum(v) / len(v) if v else None


def _mediana(v):
    return statistics.median(v) if v else None


def _num(valor):
    return float(valor) if valor is not None else None


def classificar_dificuldade(taxa):
    if taxa is None:
        return '—'
    if taxa >= 0.70:
        return 'Fácil'
    if taxa >= 0.30:
        return 'Média'
    return 'Difícil'


def classificar_discriminacao(d):
    if d is None:
        return '—'
    if d >= 0.40:
        return 'Excelente'
    if d >= 0.30:
        return 'Boa'
    if d >= 0.20:
        return 'Regular'
    if d >= 0:
        return 'Fraca'
    return 'Negativa (revisar)'


# ---------------------------------------------------------------- cálculo principal
def calcular(questionario):
    """Dicionário com visão geral, alunos, questões e indícios do questionário."""
    itens = list(questionario.itens.select_related('questao').prefetch_related('questao__alternativas').order_by('pk'))
    questoes = [i.questao for i in itens]
    valor = {i.questao_id: float(i.nota) for i in itens}
    nota_maxima = sum(valor.values())
    alternativas = {q.pk: sorted(q.alternativas.all(), key=lambda a: a.pk)
                    for q in questoes if q.tipo != 'DISSERTATIVA'}
    tipo_q = {q.pk: q.tipo for q in questoes}

    tentativas = list(questionario.tentativas.select_related('aluno')
                      .prefetch_related('respostas', 'infracoes'))
    finalizadas = [t for t in tentativas if t.finalizado]

    # respostas por questão e infrações por (tentativa, questão)
    respostas_q = defaultdict(list)          # questao_id -> [(tentativa, resposta)]
    saidas = set()                           # (tentativa_id, questao_id) com saída de aba
    infr_por_questao = Counter()
    infr_por_tipo = Counter()
    for t in tentativas:
        for inf in t.infracoes.all():
            infr_por_tipo[inf.tipo] += 1
            if inf.questao_id:
                infr_por_questao[inf.questao_id] += 1
                if inf.tipo == InfracaoQuestionario.SAIU_DA_PAGINA:
                    saidas.add((t.pk, inf.questao_id))
    for t in finalizadas:
        for r in t.respostas.all():
            respostas_q[r.questao_id].append((t, r))

    # medianas de tempo por questão (só tempos > 0 de quem viu a questão)
    mediana_q = {}
    for q in questoes:
        tempos = [r.tempo_segundos for _, r in respostas_q[q.pk] if r.tempo_segundos]
        mediana_q[q.pk] = _mediana(tempos) if len(tempos) >= MIN_AMOSTRA_MEDIANA else None

    # pontuação de cada resposta (0–1) usada na discriminação e nas taxas
    def pontuacao(q, r):
        if q.tipo == 'DISSERTATIVA':
            if r.corrigida and r.nota_atribuida is not None and valor.get(q.pk):
                return min(1.0, float(r.nota_atribuida) / valor[q.pk])
            return None
        return 1.0 if r.correta else 0.0

    # grupos superior/inferior pela nota bruta
    grupos = None
    ordenadas = sorted(finalizadas, key=lambda t: _num(t.nota_base) or 0.0)
    if len(ordenadas) >= MIN_TENTATIVAS_DISCRIMINACAO:
        k = max(1, round(len(ordenadas) * FRACAO_GRUPOS))
        grupos = ({t.pk for t in ordenadas[-k:]}, {t.pk for t in ordenadas[:k]}, k)

    # ---------------------------------------------------------- indícios por resposta
    indicios_resp = defaultdict(list)        # tentativa_id -> [(questao_n, texto, peso)]
    rapidas_erradas_q = Counter()
    acertos_com_saida_q = Counter()
    numero_q = {q.pk: n for n, q in enumerate(questoes, 1)}
    respondidas_obj = Counter()
    rapidas_obj = Counter()
    for q in questoes:
        med = mediana_q[q.pk]
        for t, r in respostas_q[q.pk]:
            tempo = r.tempo_segundos
            saiu = (t.pk, q.pk) in saidas
            n = numero_q[q.pk]
            if q.tipo != 'DISSERTATIVA' and r.alternativa_escolhida_id:
                respondidas_obj[t.pk] += 1
                limite_rapida = RAPIDA_FRACAO_MEDIANA * med if med else RAPIDA_MINIMO_S
                rapida = tempo is not None and tempo < max(limite_rapida, 1)
                if rapida:
                    rapidas_obj[t.pk] += 1
                if rapida and not r.correta:
                    rapidas_erradas_q[q.pk] += 1
                    indicios_resp[t.pk].append((n, f'Q{n}: resposta muito rápida ({formatar_tempo(tempo)}) e errada — possível chute', 1))
                elif r.correta and tempo is not None and med and tempo < max(ACERTO_RAPIDO_FRACAO * med, 1) and tempo <= max(ACERTO_RAPIDO_MINIMO_S, ACERTO_RAPIDO_FRACAO * med):
                    indicios_resp[t.pk].append((n, f'Q{n}: acerto em tempo muito curto ({formatar_tempo(tempo)}; mediana {formatar_tempo(med)})', 1))
            acertou = (pontuacao(q, r) or 0) >= 0.999
            if saiu and acertou:
                acertos_com_saida_q[q.pk] += 1
                if tempo is not None and med and tempo > DEMORADA_FRACAO_MEDIANA * med:
                    indicios_resp[t.pk].append((n, f'Q{n}: saiu da aba, demorou ({formatar_tempo(tempo)}) e acertou — possível consulta externa', 2))
                else:
                    indicios_resp[t.pk].append((n, f'Q{n}: saiu da aba nesta questão e acertou', 1))

    # ---------------------------------------------------------- alunos
    tempos_totais = [t.tempo_ativo_segundos for t in finalizadas if t.tempo_ativo_segundos]
    mediana_total = _mediana(tempos_totais) if len(tempos_totais) >= MIN_AMOSTRA_MEDIANA else None
    alunos = []
    for t in tentativas:
        infs = list(t.infracoes.all())
        tipos = Counter(i.tipo for i in infs)
        pendentes = sum(1 for r in t.respostas.all()
                        if tipo_q.get(r.questao_id) == 'DISSERTATIVA'
                        and not r.corrigida and (r.resposta_dissertativa or '').strip()) if t.finalizado else 0
        acertos = sum(1 for r in t.respostas.all() if r.correta) if t.finalizado else None
        sinais = [txt for _, txt, _ in sorted(indicios_resp[t.pk])]
        peso = sum(p for _, _, p in indicios_resp[t.pk])
        if t.finalizado:
            if respondidas_obj[t.pk] >= 3 and rapidas_obj[t.pk] / respondidas_obj[t.pk] >= 0.5:
                sinais.insert(0, f'{rapidas_obj[t.pk]} de {respondidas_obj[t.pk]} respostas objetivas muito rápidas — possível chute em série')
                peso += 2
            if mediana_total and t.tempo_ativo_segundos and t.tempo_ativo_segundos < TOTAL_RAPIDO_FRACAO * mediana_total:
                sinais.insert(0, f'Concluiu em {formatar_tempo(t.tempo_ativo_segundos)}, bem abaixo da mediana da turma ({formatar_tempo(mediana_total)})')
                peso += 2
        if tipos[InfracaoQuestionario.DEVTOOLS]:
            sinais.append(f'Tentou abrir as ferramentas de desenvolvedor ({tipos[InfracaoQuestionario.DEVTOOLS]}×)')
            peso += 2
        if len(infs) >= 3:
            sinais.append(f'{len(infs)} infrações na tentativa')
            peso += 2
        if t.tentativas_iniciadas >= 2:
            sinais.append('Abriu a prova duas vezes (recarregou ou saiu e voltou)')
        nivel = 'analisar' if peso >= 4 else ('atencao' if peso >= 2 else ('leve' if sinais else 'nenhum'))
        duracao = None
        if t.finalizado_em and t.inicio_tentativa:
            duracao = max(0, int((t.finalizado_em - t.inicio_tentativa).total_seconds()))
        if not t.finalizado:
            status = 'Bloqueado' if t.tentativas_iniciadas > 2 else 'Em andamento'
        else:
            status = 'Respondido'
        alunos.append({
            'tentativa': t,
            'nome': t.nome_respondente,
            'login': t.aluno.username if t.aluno_id else (t.identificacao_visitante or 'pelo link'),
            'visitante': t.e_visitante,
            'status': status,
            'tempo': t.tempo_ativo_segundos,
            'tempo_fmt': formatar_tempo(t.tempo_ativo_segundos),
            'duracao_fmt': formatar_tempo(duracao),
            'nota_bruta': _num(t.nota_base) if t.finalizado else None,
            'desconto': _num(t.desconto_infracoes) if t.finalizado else None,
            'nota_final': _num(t.nota_obtida) if t.finalizado else None,
            'acertos': acertos,
            'infracoes': len(infs),
            'infracoes_tipos': [(dict(InfracaoQuestionario.TIPOS)[k], v) for k, v in tipos.items()],
            'pendentes': pendentes,
            'sinais': sinais,
            'nivel': nivel,
        })
    alunos.sort(key=lambda a: (a['status'] != 'Respondido', -(a['nota_final'] or 0), a['nome'].casefold()))

    # ---------------------------------------------------------- questões
    infr_total_q = sum(infr_por_questao.values())
    media_infr_q = infr_total_q / len(questoes) if questoes else 0
    lista_questoes = []
    for n, q in enumerate(questoes, 1):
        pares = respostas_q[q.pk]
        total = len(pares)
        if q.tipo == 'DISSERTATIVA':
            em_branco = sum(1 for _, r in pares if not (r.resposta_dissertativa or '').strip())
            pend = sum(1 for _, r in pares if (r.resposta_dissertativa or '').strip() and not r.corrigida)
        else:
            em_branco = sum(1 for _, r in pares if not r.alternativa_escolhida_id)
            pend = 0
        pontos = [p for p in (pontuacao(q, r) for _, r in pares) if p is not None]
        taxa = _media(pontos)
        tempos = [r.tempo_segundos for _, r in pares if r.tempo_segundos]
        d = None
        if grupos:
            sup, inf, _k = grupos
            ps = [pontuacao(q, r) for t, r in pares if t.pk in sup]
            pi = [pontuacao(q, r) for t, r in pares if t.pk in inf]
            ps, pi = [p for p in ps if p is not None], [p for p in pi if p is not None]
            if ps and pi:
                d = _media(ps) - _media(pi)

        distribuicao, alertas_distratores = [], []
        if q.tipo != 'DISSERTATIVA':
            contagem = Counter(r.alternativa_escolhida_id for _, r in pares)
            acerto_cont = max([contagem[a.pk] for a in alternativas[q.pk] if a.correta] or [0])
            for i, a in enumerate(alternativas[q.pk]):
                qtd = contagem[a.pk]
                sup_qtd = inf_qtd = None
                if grupos:
                    sup_qtd = sum(1 for t, r in pares if t.pk in grupos[0] and r.alternativa_escolhida_id == a.pk)
                    inf_qtd = sum(1 for t, r in pares if t.pk in grupos[1] and r.alternativa_escolhida_id == a.pk)
                distribuicao.append({
                    'letra': LETRAS[i] if i < len(LETRAS) else str(i + 1),
                    'texto': texto_simples(a.texto, 90),
                    'correta': a.correta,
                    'qtd': qtd,
                    'pct': round(100 * qtd / total) if total else 0,
                    'sup': sup_qtd, 'inf': inf_qtd,
                })
                letra = distribuicao[-1]['letra']
                if not a.correta and total >= 5 and qtd == 0:
                    alertas_distratores.append(f'Alternativa {letra} não foi escolhida por ninguém (distrator pouco plausível).')
                if not a.correta and qtd > acerto_cont and qtd >= 2:
                    alertas_distratores.append(f'Alternativa {letra} (errada) foi mais escolhida que a correta: confira enunciado e gabarito.')
                if not a.correta and sup_qtd is not None and sup_qtd > inf_qtd and sup_qtd >= 2:
                    alertas_distratores.append(f'Alternativa {letra} (errada) atraiu mais o grupo de melhor desempenho que o de pior.')
            if em_branco:
                distribuicao.append({'letra': '—', 'texto': 'Em branco', 'correta': False, 'qtd': em_branco,
                                     'pct': round(100 * em_branco / total) if total else 0, 'sup': None, 'inf': None, 'branco': True})

        sinais_q = []
        if infr_por_questao[q.pk] >= 3 and infr_por_questao[q.pk] >= 2 * media_infr_q:
            sinais_q.append(f'Pico de infrações: {infr_por_questao[q.pk]} nesta questão (média {media_infr_q:.1f} por questão).')
        respondidas = sum(1 for _, r in pares if r.alternativa_escolhida_id) if q.tipo != 'DISSERTATIVA' else 0
        if respondidas >= 3 and rapidas_erradas_q[q.pk] / respondidas >= 0.30:
            sinais_q.append(f'{rapidas_erradas_q[q.pk]} respostas muito rápidas e erradas (possíveis chutes).')
        acertos_q = sum(1 for p in pontos if p >= 0.999)
        if acertos_q >= 3 and acertos_com_saida_q[q.pk] / acertos_q >= 0.30:
            sinais_q.append(f'{acertos_com_saida_q[q.pk]} de {acertos_q} acertos vieram com saída da aba nesta questão.')
        if d is not None and d < 0:
            sinais_q.append('Discriminação negativa: quem foi pior na prova acertou mais esta questão. Revise o gabarito/enunciado.')

        lista_questoes.append({
            'n': n, 'questao': q, 'tipo': q.get_tipo_display(), 'dissertativa': q.tipo == 'DISSERTATIVA',
            'enunciado': texto_simples(q.enunciado),
            'valor': valor[q.pk],
            'respostas': total, 'em_branco': em_branco, 'pendentes': pend,
            'taxa': taxa, 'taxa_pct': round(taxa * 100) if taxa is not None else None,
            'dificuldade': classificar_dificuldade(taxa),
            'tempo_medio': _media(tempos), 'tempo_mediano': _mediana(tempos),
            'tempo_medio_fmt': formatar_tempo(_media(tempos)), 'tempo_mediano_fmt': formatar_tempo(_mediana(tempos)),
            'discriminacao': d, 'discriminacao_fmt': f'{d:+.2f}'.replace('.', ',') if d is not None else '—',
            'discriminacao_classe': classificar_discriminacao(d),
            'infracoes': infr_por_questao[q.pk],
            'distribuicao': distribuicao, 'alertas_distratores': alertas_distratores,
            'sinais': sinais_q,
        })

    # ---------------------------------------------------------- visão geral
    finais = [_num(t.nota_obtida) for t in finalizadas]
    brutas = [_num(t.nota_base) for t in finalizadas if t.nota_base is not None]
    from .views import _dados_notas   # público-alvo (alunos das turmas) e pendências
    _, resumo_publico = _dados_notas(questionario, 'nome')
    faixas = [0, 0, 0, 0]   # <25%, 25–50%, 50–75%, ≥75% da nota máxima
    for v in finais:
        frac = v / nota_maxima if nota_maxima else 0
        faixas[min(3, int(frac * 4)) if frac < 1 else 3] += 1
    maior_faixa = max(faixas) or 1
    geral = {
        'nota_maxima': nota_maxima,
        'questoes': len(questoes),
        'tentativas': len(tentativas),
        'finalizadas': len(finalizadas),
        'em_andamento': sum(1 for a in alunos if a['status'] == 'Em andamento'),
        'bloqueadas': sum(1 for a in alunos if a['status'] == 'Bloqueado'),
        'visitantes': sum(1 for t in tentativas if t.e_visitante),
        'publico_total': resumo_publico['total'],
        'publico_responderam': resumo_publico['responderam'],
        'publico_pendentes': resumo_publico['nao_responderam'],
        'media_bruta': _media(brutas), 'media_final': _media(finais),
        'mediana_bruta': _mediana(brutas), 'mediana_final': _mediana(finais),
        'menor': min(finais) if finais else None, 'maior': max(finais) if finais else None,
        'desvio': statistics.pstdev(finais) if len(finais) > 1 else None,
        'tempo_medio': _media(tempos_totais), 'tempo_mediano': _mediana(tempos_totais),
        'tempo_min': min(tempos_totais) if tempos_totais else None,
        'tempo_max': max(tempos_totais) if tempos_totais else None,
        'sem_tempo': len(finalizadas) - len(tempos_totais),
        'infracoes': sum(infr_por_tipo.values()),
        'infracoes_tipos': [(rot, infr_por_tipo[k]) for k, rot in InfracaoQuestionario.TIPOS],
        'tentativas_com_infracao': sum(1 for a in alunos if a['infracoes']),
        'desconto_total': sum(a['desconto'] or 0 for a in alunos),
        'dissertativas_pendentes': sum(a['pendentes'] for a in alunos),
        'faixas': [{'rotulo': r, 'qtd': q, 'largura': round(100 * q / maior_faixa)}
                   for r, q in zip(['0–25%', '25–50%', '50–75%', '75–100%'], faixas)],
        'com_indicios': sum(1 for a in alunos if a['nivel'] in ('analisar', 'atencao')),
        'grupos_k': grupos[2] if grupos else None,
    }
    for chave in ('tempo_medio', 'tempo_mediano', 'tempo_min', 'tempo_max'):
        geral[chave + '_fmt'] = formatar_tempo(geral[chave])

    return {
        'questionario': questionario,
        'geral': geral,
        'alunos': alunos,
        'questoes': lista_questoes,
        'gerado_em': timezone.localtime(),
        'tem_sinais': any(a['sinais'] for a in alunos),
        'parametros': {
            'rapida_pct': int(RAPIDA_FRACAO_MEDIANA * 100), 'rapida_min': RAPIDA_MINIMO_S,
            'demorada': DEMORADA_FRACAO_MEDIANA, 'grupos_pct': int(FRACAO_GRUPOS * 100),
            'min_discriminacao': MIN_TENTATIVAS_DISCRIMINACAO,
        },
    }

