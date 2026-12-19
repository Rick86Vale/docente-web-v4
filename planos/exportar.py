# Path: planos/exportar.py
"""Exportação do plano de aula em Word (.docx).

O .docx é um ZIP com XML (Office Open XML). Ele é montado aqui com a biblioteca padrão do Python
(zipfile), sem depender de python-docx: abre no Word, no LibreOffice e no Google Docs. O PDF sai da
página de impressão (Imprimir > Salvar como PDF), que tem um layout próprio para papel.
"""
import io
import zipfile
from xml.sax.saxutils import escape

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'

CONTENT_TYPES = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
</Types>'''

RELS = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
</Relationships>'''

DOC_RELS = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>'''

STYLES = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="{W}">
<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/><w:sz w:val="22"/><w:lang w:val="pt-BR"/></w:rPr></w:rPrDefault>
<w:pPrDefault><w:pPr><w:spacing w:after="100" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:after="60"/></w:pPr><w:rPr><w:b/><w:color w:val="3730A3"/><w:sz w:val="40"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:pPr><w:keepNext/><w:spacing w:before="280" w:after="80"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:color w:val="1E3A8A"/><w:sz w:val="28"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Subtitulo"><w:name w:val="Subtitulo"/><w:basedOn w:val="Normal"/><w:rPr><w:color w:val="475569"/><w:sz w:val="20"/></w:rPr></w:style>
<w:style w:type="table" w:styleId="Tabela"><w:name w:val="Tabela"/><w:tblPr><w:tblBorders>
<w:top w:val="single" w:sz="4" w:color="CBD5E1"/><w:left w:val="single" w:sz="4" w:color="CBD5E1"/><w:bottom w:val="single" w:sz="4" w:color="CBD5E1"/>
<w:right w:val="single" w:sz="4" w:color="CBD5E1"/><w:insideH w:val="single" w:sz="4" w:color="CBD5E1"/><w:insideV w:val="single" w:sz="4" w:color="CBD5E1"/>
</w:tblBorders><w:tblCellMar><w:top w:w="60" w:type="dxa"/><w:left w:w="100" w:type="dxa"/><w:bottom w:w="60" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>
</w:styles>'''


def _run(texto, negrito=False):
    props = '<w:rPr><w:b/></w:rPr>' if negrito else ''
    partes = str(texto).split('\n')
    corpo = '<w:br/>'.join(f'<w:t xml:space="preserve">{escape(p)}</w:t>' for p in partes)
    return f'<w:r>{props}{corpo}</w:r>'


def _p(texto='', estilo=None, negrito=False, rotulo=None):
    ppr = f'<w:pPr><w:pStyle w:val="{estilo}"/></w:pPr>' if estilo else ''
    runs = (_run(rotulo, True) if rotulo else '') + (_run(texto, negrito) if texto != '' else '')
    return f'<w:p>{ppr}{runs}</w:p>'


def _lista(itens):
    return ''.join(_p(f'•  {i}') for i in itens) or _p('—')


def _celula(texto, largura, negrito=False, fundo=None):
    sombra = f'<w:shd w:val="clear" w:color="auto" w:fill="{fundo}"/>' if fundo else ''
    paragrafos = ''.join(_p(l, negrito=negrito) for l in (str(texto).split('\n') or ['']))
    return f'<w:tc><w:tcPr><w:tcW w:w="{largura}" w:type="dxa"/>{sombra}</w:tcPr>{paragrafos}</w:tc>'


def _tabela(cabecalho, linhas, larguras):
    grade = ''.join(f'<w:gridCol w:w="{l}"/>' for l in larguras)
    topo = '<w:tr><w:trPr><w:tblHeader/></w:trPr>' + ''.join(
        _celula(c, l, True, 'EEF2FF') for c, l in zip(cabecalho, larguras)) + '</w:tr>'
    corpo = ''.join('<w:tr>' + ''.join(_celula(c, l) for c, l in zip(linha, larguras)) + '</w:tr>' for linha in linhas)
    return (f'<w:tbl><w:tblPr><w:tblStyle w:val="Tabela"/><w:tblW w:w="{sum(larguras)}" w:type="dxa"/></w:tblPr>'
            f'<w:tblGrid>{grade}</w:tblGrid>{topo}{corpo}</w:tbl>')


def _core(plano):
    from django.utils import timezone
    agora = timezone.now().strftime('%Y-%m-%dT%H:%M:%SZ')
    autor = escape(plano.professor.get_full_name() or plano.professor.username)
    return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<dc:title>{escape(plano.titulo)}</dc:title><dc:creator>{autor}</dc:creator><dc:language>pt-BR</dc:language>
<dcterms:created xsi:type="dcterms:W3CDTF">{agora}</dcterms:created><dcterms:modified xsi:type="dcterms:W3CDTF">{agora}</dcterms:modified>
</cp:coreProperties>'''


def identificacao(plano):
    """[(rótulo, valor)] da identificação, também usado na impressão."""
    itens = [('Disciplina', plano.disciplina.nome)]
    if plano.turma_id:
        itens.append(('Turma', plano.turma.nome))
    if plano.ano_serie:
        itens.append(('Ano/série', plano.ano_serie))
    if plano.data:
        quando = plano.data.strftime('%d/%m/%Y') + (plano.horario.strftime(' às %H:%M') if plano.horario else '')
        itens.append(('Data', quando))
    aulas = f'{plano.quantidade_aulas} aula(s) de {plano.duracao_min} min' if plano.quantidade_aulas > 1 else f'{plano.duracao_min} min'
    itens.append(('Duração', aulas))
    if plano.metodologia:
        itens.append(('Metodologia', plano.get_metodologia_display()))
    itens.append(('Professor(a)', plano.professor.get_full_name() or plano.professor.username))
    return itens


def docx(plano):
    """Bytes do .docx do plano."""
    corpo = [_p(plano.titulo, 'Title'),
             _p(' · '.join(f'{r}: {v}' for r, v in identificacao(plano)), 'Subtitulo')]

    habilidades = list(plano.habilidades.all())
    corpo.append(_p('Alinhamento curricular (BNCC)', 'Heading1'))
    corpo.append(''.join(_p(h.descricao, rotulo=f'{h.codigo} – ') for h in habilidades) or _p('—'))

    corpo.append(_p('Objetivos de aprendizagem', 'Heading1'))
    corpo.append(_lista(plano.linhas('objetivos')))

    etapas = list(plano.etapas.all())
    corpo.append(_p(f'Roteiro da aula ({sum(e.minutos for e in etapas)} de {plano.minutos_total} min)', 'Heading1'))
    if etapas:
        corpo.append(_tabela(['Etapa', 'Tempo', 'O que acontece'],
                             [(e.titulo, f'{e.minutos} min', e.descricao or '—') for e in etapas], [2600, 1000, 5400]))
    else:
        corpo.append(_p('—'))

    if plano.atividades_sugeridas.strip():
        corpo.append(_p('Atividades e exercícios', 'Heading1'))
        corpo.append(_lista(plano.linhas('atividades_sugeridas')))
    if plano.topicos_slides.strip():
        corpo.append(_p('Tópicos dos slides', 'Heading1'))
        corpo.append(''.join(_p(f'{i}. {t}') for i, t in enumerate(plano.linhas('topicos_slides'), 1)))

    recursos = list(plano.recursos.all())
    corpo.append(_p('Recursos e materiais', 'Heading1'))
    corpo.append(''.join(_p(r.titulo + (f' — {r.url}' if r.url else '') + (f' ({r.observacao})' if r.observacao else ''),
                            rotulo=f'{r.get_tipo_display()}: ') for r in recursos) or _p('—'))

    corpo.append(_p('Avaliação da aprendizagem', 'Heading1'))
    corpo.append(_p('', rotulo='Critérios'))
    corpo.append(_lista(plano.linhas('avaliacao_criterios')))
    corpo.append(_p('', rotulo='Instrumentos'))
    corpo.append(_lista(plano.linhas('avaliacao_instrumentos')))

    if plano.obs_funcionou or plano.obs_duvidas or plano.obs_ajustes:
        corpo.append(_p('Observações pós-aula', 'Heading1'))
        for rotulo, valor in (('O que funcionou: ', plano.obs_funcionou), ('Dúvidas recorrentes: ', plano.obs_duvidas),
                              ('Ajustes para a próxima turma: ', plano.obs_ajustes)):
            if valor:
                corpo.append(_p(valor, rotulo=rotulo))

    secao = ('<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
             '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr>')
    documento = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document xmlns:w="{W}"><w:body>'
                 + ''.join(corpo) + secao + '</w:body></w:document>')

    saida = io.BytesIO()
    with zipfile.ZipFile(saida, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', CONTENT_TYPES)
        z.writestr('_rels/.rels', RELS)
        z.writestr('word/_rels/document.xml.rels', DOC_RELS)
        z.writestr('word/document.xml', documento)
        z.writestr('word/styles.xml', STYLES)
        z.writestr('docProps/core.xml', _core(plano))
    return saida.getvalue()
