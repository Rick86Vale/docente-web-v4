"""PDF das estatísticas do questionário (ReportLab, já usado nos relatórios do projeto).

Recebe o dicionário de estatisticas.calcular() e devolve os bytes do PDF (A4 retrato)."""
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (CondPageBreak, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer,
                                Table, TableStyle)

INDIGO = colors.HexColor('#4338ca')
INDIGO_CLARO = colors.HexColor('#eef2ff')
TINTA = colors.HexColor('#0f172a')
TEXTO = colors.HexColor('#334155')
SUAVE = colors.HexColor('#64748b')
LINHA = colors.HexColor('#e2e8f0')
VERDE = colors.HexColor('#15803d')
VERMELHO = colors.HexColor('#b91c1c')
AMBAR_CLARO = colors.HexColor('#fff7ed')
AMBAR = colors.HexColor('#9a3412')
LARGURA = A4[0] - 32 * mm


def _n(valor, casas=2):
    if valor is None:
        return '—'
    return f'{valor:,.{casas}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def _estilos():
    base = getSampleStyleSheet()
    e = {
        'titulo': ParagraphStyle('t', parent=base['Title'], fontName='Helvetica-Bold', fontSize=17, textColor=TINTA,
                                 alignment=0, spaceAfter=2, leading=21),
        'sub': ParagraphStyle('s', parent=base['Normal'], fontSize=9, textColor=SUAVE, leading=12),
        'h2': ParagraphStyle('h2', parent=base['Heading2'], fontName='Helvetica-Bold', fontSize=12, textColor=INDIGO,
                             spaceBefore=12, spaceAfter=6, leading=15),
        'h3': ParagraphStyle('h3', parent=base['Heading3'], fontName='Helvetica-Bold', fontSize=10, textColor=TINTA,
                             spaceBefore=8, spaceAfter=3, leading=13),
        'p': ParagraphStyle('p', parent=base['Normal'], fontSize=8.5, textColor=TEXTO, leading=11.5),
        'peq': ParagraphStyle('peq', parent=base['Normal'], fontSize=7.5, textColor=SUAVE, leading=10),
        'cel': ParagraphStyle('cel', parent=base['Normal'], fontSize=7.8, textColor=TEXTO, leading=10),
        'cab': ParagraphStyle('cab', parent=base['Normal'], fontName='Helvetica-Bold', fontSize=7.4, textColor=colors.white, leading=9.5),
        'aviso': ParagraphStyle('av', parent=base['Normal'], fontSize=8, textColor=AMBAR, leading=11),
        'num': ParagraphStyle('num', parent=base['Normal'], fontName='Helvetica-Bold', fontSize=13, textColor=TINTA,
                              leading=16, alignment=TA_CENTER),
        'rot': ParagraphStyle('rot', parent=base['Normal'], fontSize=7, textColor=SUAVE, leading=9, alignment=TA_CENTER),
    }
    return e


def _tabela(linhas, larguras, e, alinhar_direita=(), zebra=True):
    dados = [[Paragraph(escape(str(c)), e['cab']) for c in linhas[0]]]
    for linha in linhas[1:]:
        dados.append([c if hasattr(c, 'wrap') else Paragraph(escape(str(c)), e['cel']) for c in linha])
    t = Table(dados, colWidths=larguras, repeatRows=1)
    estilo = [
        ('BACKGROUND', (0, 0), (-1, 0), INDIGO),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LINEBELOW', (0, 1), (-1, -1), 0.4, LINHA),
        ('TOPPADDING', (0, 0), (-1, -1), 3), ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('LEFTPADDING', (0, 0), (-1, -1), 4), ('RIGHTPADDING', (0, 0), (-1, -1), 4),
    ]
    if zebra:
        for i in range(2, len(dados), 2):
            estilo.append(('BACKGROUND', (0, i), (-1, i), colors.HexColor('#f8fafc')))
    t.setStyle(TableStyle(estilo))
    return t


def _cartoes(pares, e, por_linha=4):
    """Quadro de números (rótulo + valor), como os cartões do painel."""
    celulas = [[Paragraph(escape(v), e['num']), Paragraph(escape(r.upper()), e['rot'])] for r, v in pares]
    linhas = []
    for i in range(0, len(celulas), por_linha):
        grupo = celulas[i:i + por_linha]
        grupo += [['', '']] * (por_linha - len(grupo))
        linhas.append([Table([[c[0]], [c[1]]], colWidths=[LARGURA / por_linha - 6]) if c[0] else '' for c in grupo])
    t = Table(linhas, colWidths=[LARGURA / por_linha] * por_linha)
    t.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.5, LINHA), ('INNERGRID', (0, 0), (-1, -1), 0.5, LINHA),
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f8fafc')),
        ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    return t


def gerar_pdf(dados):
    e = _estilos()
    q = dados['questionario']
    g = dados['geral']
    gerado = dados['gerado_em'].strftime('%d/%m/%Y às %H:%M')
    buf = BytesIO()

    def rodape(canvas, doc):
        canvas.saveState()
        canvas.setFont('Helvetica', 7)
        canvas.setFillColor(SUAVE)
        canvas.drawString(16 * mm, 10 * mm, f'Docente Web · Estatísticas: {q.titulo[:80]}')
        canvas.drawRightString(A4[0] - 16 * mm, 10 * mm, f'Página {doc.page}')
        canvas.setStrokeColor(INDIGO)
        canvas.setLineWidth(2)
        canvas.line(16 * mm, A4[1] - 10 * mm, A4[0] - 16 * mm, A4[1] - 10 * mm)
        canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm,
                            bottomMargin=17 * mm, title=f'Estatísticas - {q.titulo}', author='Docente Web')
    s = []

    # ------------------------------------------------------------------ capa / resumo
    s.append(Paragraph(escape(q.titulo), e['titulo']))
    detalhes = [f'Gerado em {gerado}', f'{g["questoes"]} questões', f'nota máxima {_n(g["nota_maxima"])}']
    if q.disciplina_id:
        detalhes.insert(0, q.disciplina.nome)
    s.append(Paragraph(escape(' · '.join(detalhes)), e['sub']))
    s.append(Spacer(1, 8))

    s.append(Paragraph('1. Visão geral da atividade', e['h2']))
    s.append(_cartoes([
        ('Entregas', f'{g["finalizadas"]}'),
        ('Média final', _n(g['media_final'])),
        ('Mediana final', _n(g['mediana_final'])),
        ('Tempo mediano', g['tempo_mediano_fmt']),
        ('Média bruta', _n(g['media_bruta'])),
        ('Menor / maior', f'{_n(g["menor"])} / {_n(g["maior"])}'),
        ('Infrações', f'{g["infracoes"]}'),
        ('Com indícios', f'{g["com_indicios"]}'),
    ], e))
    s.append(Spacer(1, 8))
    linhas = [['Indicador', 'Valor']]
    linhas += [
        ['Público (alunos das turmas)', f'{g["publico_total"]} · responderam {g["publico_responderam"]} · pendentes {g["publico_pendentes"]}'],
        ['Tentativas', f'{g["tentativas"]} (entregues {g["finalizadas"]}, em andamento {g["em_andamento"]}, bloqueadas {g["bloqueadas"]}, pelo link {g["visitantes"]})'],
        ['Nota bruta: média / mediana', f'{_n(g["media_bruta"])} / {_n(g["mediana_bruta"])}'],
        ['Nota final: média / mediana', f'{_n(g["media_final"])} / {_n(g["mediana_final"])}'],
        ['Desvio padrão (nota final)', _n(g['desvio'])],
        ['Tempo ativo: médio / mediano', f'{g["tempo_medio_fmt"]} / {g["tempo_mediano_fmt"]}'],
        ['Tempo ativo: mínimo / máximo', f'{g["tempo_min_fmt"]} / {g["tempo_max_fmt"]}'],
        ['Infrações por tipo', '; '.join(f'{r}: {n}' for r, n in g['infracoes_tipos'])],
        ['Desconto total aplicado', f'{_n(g["desconto_total"])} ponto(s) em {g["tentativas_com_infracao"]} tentativa(s)'],
        ['Dissertativas a corrigir', str(g['dissertativas_pendentes'])],
        ['Distribuição das notas finais', ' · '.join(f'{f["rotulo"]}: {f["qtd"]}' for f in g['faixas'])],
    ]
    s.append(_tabela(linhas, [55 * mm, LARGURA - 55 * mm], e))
    if g['sem_tempo']:
        s.append(Spacer(1, 4))
        s.append(Paragraph(escape(f'{g["sem_tempo"]} entrega(s) sem medição de tempo (feitas antes deste recurso ou encerradas sem envio).'), e['peq']))

    # ------------------------------------------------------------------ alunos
    s.append(PageBreak())
    s.append(Paragraph('2. Desempenho e tempo por respondente', e['h2']))
    linhas = [['Respondente', 'Situação', 'Tempo ativo', 'Bruta', 'Desc.', 'Final', 'Infr.', 'Pend.']]
    for a in dados['alunos']:
        nome = Paragraph(f'<b>{escape(a["nome"])}</b><br/><font color="#64748b" size="6.8">{escape(a["login"])}</font>', e['cel'])
        linhas.append([nome, a['status'], a['tempo_fmt'], _n(a['nota_bruta']), _n(a['desconto']), _n(a['nota_final']),
                       a['infracoes'], a['pendentes'] or '—'])
    if len(linhas) == 1:
        linhas.append(['Nenhuma tentativa ainda.', '', '', '', '', '', '', ''])
    s.append(_tabela(linhas, [52 * mm, 24 * mm, 22 * mm, 15 * mm, 14 * mm, 15 * mm, 18 * mm, LARGURA - 160 * mm], e))
    s.append(Spacer(1, 4))
    s.append(Paragraph('Bruta = soma das questões acertadas/corrigidas; Desc. = 0,5 por infração; Final = Bruta - Desc. (mínimo 0). '
                       'Pend. = dissertativas aguardando correção (valem 0 até serem corrigidas).', e['peq']))

    # ------------------------------------------------------------------ questões
    s.append(PageBreak())
    s.append(Paragraph('3. Impacto das questões', e['h2']))
    linhas = [['Nº', 'Questão', 'Acerto', 'Dificuldade', 'Tempo méd.', 'Discrim.', 'Infr.']]
    for item in dados['questoes']:
        linhas.append([item['n'], Paragraph(f'{escape(item["enunciado"][:110])}<br/><font color="#64748b" size="6.8">{escape(item["tipo"])} · valor {_n(item["valor"])}</font>', e['cel']),
                       f'{item["taxa_pct"]}%' if item['taxa_pct'] is not None else '—', item['dificuldade'],
                       item['tempo_medio_fmt'], f'{item["discriminacao_fmt"]} {item["discriminacao_classe"] if item["discriminacao"] is not None else ""}'.strip(),
                       item['infracoes']])
    s.append(_tabela(linhas, [9 * mm, LARGURA - 104 * mm, 15 * mm, 19 * mm, 20 * mm, 30 * mm, 11 * mm], e))
    s.append(Spacer(1, 4))
    p = dados['parametros']
    s.append(Paragraph(escape(
        f'Acerto: % de acertos (dissertativas: média da nota atribuída sobre o valor, só as já corrigidas). Dificuldade: fácil >= 70%, '
        f'média 30-69%, difícil < 30%. Discriminação: acerto do grupo superior menos o do inferior ({p["grupos_pct"]}% melhores e '
        f'piores pela nota bruta; exige {p["min_discriminacao"]} entregas): >= 0,40 excelente, 0,30 boa, 0,20 regular, abaixo fraca; '
        f'negativa pede revisão.'), e['peq']))

    for item in dados['questoes']:
        bloco = [Paragraph(f'Questão {item["n"]} · {escape(item["tipo"])}', e['h3']),
                 Paragraph(escape(item['enunciado']), e['p']), Spacer(1, 3)]
        resumo = (f'Respostas: {item["respostas"]} · em branco: {item["em_branco"]} · acerto: '
                  f'{(str(item["taxa_pct"]) + "%") if item["taxa_pct"] is not None else "—"} ({item["dificuldade"]}) · '
                  f'tempo médio {item["tempo_medio_fmt"]}, mediano {item["tempo_mediano_fmt"]} · discriminação '
                  f'{item["discriminacao_fmt"]} · infrações na questão: {item["infracoes"]}')
        if item['pendentes']:
            resumo += f' · {item["pendentes"]} a corrigir'
        bloco.append(Paragraph(escape(resumo), e['peq']))
        if item['distribuicao']:
            linhas = [['Alt.', 'Texto', 'Escolhas', '%', 'Grupo sup.', 'Grupo inf.']]
            for d in item['distribuicao']:
                letra = Paragraph(f'<b><font color="{"#15803d" if d["correta"] else "#334155"}">{escape(d["letra"])}{" (correta)" if d["correta"] else ""}</font></b>', e['cel'])
                linhas.append([letra, d['texto'] or '(imagem)', d['qtd'], f'{d["pct"]}%',
                               d['sup'] if d['sup'] is not None else '—', d['inf'] if d['inf'] is not None else '—'])
            bloco += [Spacer(1, 3), _tabela(linhas, [22 * mm, LARGURA - 98 * mm, 18 * mm, 14 * mm, 22 * mm, 22 * mm], e)]
        for texto in item['alertas_distratores'] + item['sinais']:
            bloco.append(Paragraph('• ' + escape(texto), e['aviso']))
        s.append(CondPageBreak(45 * mm))
        s.append(KeepTogether(bloco))

    # ------------------------------------------------------------------ indícios
    s.append(PageBreak())
    s.append(Paragraph('4. Indicadores de tentativa real, chute ou consulta', e['h2']))
    aviso = Table([[Paragraph(
        '<b>Leitura pedagógica, não acusação.</b> Os sinais abaixo comparam o comportamento de cada respondente com o da turma '
        '(tempo ativo por questão, saídas da aba, infrações). Eles indicam onde vale olhar com mais atenção e conversar com o '
        'estudante; não comprovam chute nem cola. O tempo é medido no navegador e só conta com a prova visível e em foco.', e['aviso'])]],
        colWidths=[LARGURA])
    aviso.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), AMBAR_CLARO), ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor('#fed7aa')),
                               ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
                               ('LEFTPADDING', (0, 0), (-1, -1), 8), ('RIGHTPADDING', (0, 0), (-1, -1), 8)]))
    s += [aviso, Spacer(1, 6)]
    rotulos = {'analisar': 'Analisar', 'atencao': 'Atenção', 'leve': 'Leve'}
    linhas = [['Respondente', 'Nível', 'Sinais observados']]
    for a in dados['alunos']:
        if a['sinais']:
            linhas.append([a['nome'], rotulos.get(a['nivel'], '—'),
                           Paragraph('<br/>'.join('• ' + escape(x) for x in a['sinais']), e['cel'])])
    if len(linhas) == 1:
        linhas.append(['Nenhum sinal encontrado.', '', ''])
    s.append(_tabela(linhas, [45 * mm, 18 * mm, LARGURA - 63 * mm], e))
    s.append(Spacer(1, 6))
    s.append(Paragraph(escape(
        f'Critérios: resposta muito rápida = abaixo de {p["rapida_pct"]}% da mediana da questão (ou {p["rapida_min"]} s quando há '
        f'menos de 3 tempos); demorada = acima de {str(p["demorada"]).replace(".", ",")}x a mediana; chute em série = metade ou mais '
        'das objetivas muito rápidas; tempo total muito baixo = abaixo de 35% da mediana da turma. Nível: Analisar (vários sinais '
        'fortes), Atenção (algum sinal forte), Leve (sinal isolado).'), e['peq']))

    doc.build(s, onFirstPage=rodape, onLaterPages=rodape)
    return buf.getvalue()
