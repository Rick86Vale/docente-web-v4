"""Gera o .pptx de uma aula a partir do Markdown, no modelo visual da disciplina.

Regras do conteúdo (as mesmas da prévia da página "Customizar slides"):
- uma linha com --- separa os slides;
- se a primeira linha do slide começa com #, ela vira o título; senão o título é "Tópico da Aula".

Cada slide é montado em blocos, na ordem em que aparecem no Markdown:
- TEXTO: parágrafos e tópicos (- item), com **negrito** e `código em linha`;
- CÓDIGO (``` ... ```): no mesmo estilo da impressão da apostila (static/css/impressao.css +
  codigo.css): fundo creme, barra verde à esquerda, números de linha em cinza separados por
  um fio e as cores de sintaxe do site (Pygments, com a mesma detecção de linguagem da aula);
- IMAGEM (![...](/media/...) ou <img src="/media/...">): lida do próprio servidor. Com texto
  ou código no slide, as imagens vão para uma coluna à direita; sozinhas, ficam centralizadas.
Se o conteúdo não couber, as fontes são reduzidas proporcionalmente (até um mínimo legível).
Imagens externas (http...) não são baixadas: ficam de fora do arquivo.
O formato é 16:9, igual à prévia.
"""
import io
import math
import os
import re
from urllib.parse import unquote

from django.conf import settings
from django.contrib.staticfiles import finders
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR
from pptx.util import Emu, Inches, Pt
from pygments.lexers import TextLexer, get_lexer_by_name
from pygments.token import Comment, Generic, Keyword, Name, Number, Operator, Punctuation, String
from pygments.util import ClassNotFound

from ..slides_modelos import MODELO_PADRAO, modelo_slides
from ..templatetags.markdown_extras import _ABRE_CERCA, _detectar_linguagem

LARGURA, ALTURA = Inches(13.333), Inches(7.5)   # 16:9
MARGEM = Inches(0.7)
AREA_TOPO, AREA_ALTURA = Inches(1.85), Inches(5.25)
ESPACO = Inches(0.18)                            # entre blocos

TEXTO_PT, CODIGO_PT = 20, 15                     # tamanhos de partida (reduzidos se não couber)
MIN_FATOR = 0.5

# Código: mesmo visual da impressão
COD_FUNDO, COD_BARRA, COD_NUM, COD_FIO, COD_TEXTO = 'F4F2EC', '1F7A35', 'A39E93', 'E3DFD5', '1F2937'
FONTE_CODIGO = 'Consolas'

# Cores de sintaxe de static/css/codigo.css (da mais específica para a mais geral)
CORES_SINTAXE = [
    (Keyword.Constant, 'D35400', True, False),
    (Keyword.Type, '1565C0', False, False),
    (Keyword, 'C2185B', True, False),
    (Operator.Word, 'C2185B', True, False),
    (Name.Builtin, '1565C0', False, False),
    (Name.Function, '7B1FA2', False, False),
    (Name.Class, 'B45309', True, False),
    (Name.Namespace, 'B45309', True, False),
    (Name.Exception, 'B45309', True, False),
    (Name.Decorator, 'B45309', False, False),
    (Name.Attribute, '1565C0', False, False),
    (Name.Tag, 'C2185B', False, False),
    (String.Escape, '00838F', False, False),
    (String.Interpol, '00838F', False, False),
    (String, '2E7D32', False, False),
    (Number, '00838F', False, False),
    (Comment.Preproc, '6A1B9A', False, False),
    (Comment.PreprocFile, '6A1B9A', False, False),
    (Comment, '78869A', False, True),
    (Operator, 'C2185B', False, False),
    (Punctuation, '475569', False, False),
    (Generic.Prompt, '78869A', False, False),
]

_IMG_MD = re.compile(r'!\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)(\{[^}]*\})?')
_IMG_HTML = re.compile(r'<img\b[^>]*\bsrc\s*=\s*["\']([^"\']+)["\'][^>]*>', re.I)
_FORMATOS_PPTX = {'PNG', 'JPEG', 'GIF', 'BMP', 'TIFF'}


# ---------------------------------------------------------------------- utilidades
def _cor(hexa):
    return RGBColor.from_string(hexa)


def _fundo(slide, hexa):
    preenchimento = slide.background.fill
    preenchimento.solid()
    preenchimento.fore_color.rgb = _cor(hexa)


def _retangulo(slide, esquerda, topo, largura, altura, hexa):
    forma = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, esquerda, topo, largura, altura)
    forma.fill.solid()
    forma.fill.fore_color.rgb = _cor(hexa)
    forma.line.fill.background()
    forma.shadow.inherit = False
    return forma


def _estilizar(forma, tamanho, cor, fonte, negrito=False):
    for paragrafo in forma.text_frame.paragraphs:
        for trecho in paragrafo.runs or [paragrafo]:
            f = trecho.font
            f.size = Pt(tamanho)
            f.color.rgb = _cor(cor)
            f.name = fonte
            f.bold = negrito


def _posicionar(forma, esquerda, topo, largura, altura):
    forma.left, forma.top, forma.width, forma.height = esquerda, topo, largura, altura


def _caixa(slide, esquerda, topo, largura, altura, margem=0):
    caixa = slide.shapes.add_textbox(esquerda, topo, largura, altura)
    tf = caixa.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = margem
    tf.vertical_anchor = MSO_ANCHOR.TOP
    return tf


def _linhas_estimadas(texto, largura_emu, tamanho_pt, largura_char=0.5):
    """Quantas linhas um texto ocupa numa caixa (estimativa pela largura média dos caracteres)."""
    por_linha = max(8, int(Emu(largura_emu).pt / (tamanho_pt * largura_char)))
    return max(1, math.ceil(len(texto) / por_linha))


# ---------------------------------------------------------------------- divisão do conteúdo
def dividir_slides(conteudo_markdown):
    """[(titulo, corpo), ...] na mesma regra usada pela prévia."""
    conteudo = (conteudo_markdown or '').replace('\r\n', '\n').replace('\r', '\n')
    slides = []
    for secao in re.split(r'\n---\n', conteudo):
        secao = secao.strip()
        if not secao:
            continue
        linhas = secao.split('\n')
        if linhas[0].strip().startswith('#'):
            slides.append((linhas[0].replace('#', '').strip(), '\n'.join(linhas[1:]).strip()))
        else:
            slides.append(('Tópico da Aula', secao))
    return slides


def _blocos(corpo):
    """Divide o corpo do slide em [('texto', [linhas]) | ('codigo', linguagem, código) | ('imagem', src)]."""
    blocos, texto = [], []

    def fechar_texto():
        if any(l.strip() for l in texto):
            blocos.append(('texto', list(texto)))
        texto.clear()

    linhas = corpo.split('\n')
    i = 0
    while i < len(linhas):
        m = _ABRE_CERCA.match(linhas[i])
        if m:
            cerca = m.group('cerca')
            fecha = re.compile(r'^[ \t]{0,3}' + re.escape(cerca[0]) + '{' + str(len(cerca)) + r',}\s*$')
            j = i + 1
            while j < len(linhas) and not fecha.match(linhas[j]):
                j += 1
            codigo = '\n'.join(linhas[i + 1:j]).rstrip('\n')
            info = m.group('info').strip().split()
            fechar_texto()
            blocos.append(('codigo', (info[0].lstrip('.{') if info else '') or _detectar_linguagem(codigo), codigo))
            i = j + 1
            continue
        imagens = [s for s in _IMG_MD.findall(linhas[i])] + _IMG_HTML.findall(linhas[i])
        if imagens:
            resto = _IMG_HTML.sub('', _IMG_MD.sub('', linhas[i])).strip()
            if resto:
                texto.append(resto)
            fechar_texto()
            blocos.extend(('imagem', src if isinstance(src, str) else src[0]) for src in imagens)
        else:
            texto.append(linhas[i])
        i += 1
    fechar_texto()
    return blocos


# ---------------------------------------------------------------------- texto
_TRECHOS = re.compile(r'(\*\*[^*]+\*\*|__[^_]+__|`[^`]+`)')


def _trechos(linha):
    """[(texto, estilo)] com estilo None, 'negrito' ou 'codigo'."""
    saida = []
    for p in _TRECHOS.split(linha):
        if not p:
            continue
        if p[:2] in ('**', '__') and len(p) > 4:
            saida.append((p[2:-2], 'negrito'))
        elif p[0] == '`' and len(p) > 2:
            saida.append((p[1:-1], 'codigo'))
        else:
            saida.append((p, None))
    return saida


def _paragrafos(linhas):
    """[(eh_topico, nivel, texto)] sem as marcações de Markdown que não cabem no PowerPoint."""
    saida = []
    for linha in linhas:
        if not linha.strip():
            continue
        topico = re.match(r'^(\s*)([-*+]|\d+[.)])\s+(.*)$', linha)
        if topico:
            nivel = min(2, len(topico.group(1).replace('\t', '    ')) // 2)
            marcador, texto = topico.group(2), topico.group(3)
            if marcador[0].isdigit():
                texto = marcador + ' ' + texto
                eh_topico = False
            else:
                eh_topico = True
        else:
            nivel, eh_topico, texto = 0, False, linha.strip()
        texto = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', texto)        # links → só o texto
        texto = re.sub(r'^#{1,6}\s*', '', texto)                       # subtítulos
        texto = re.sub(r'^>\s?', '', texto)                            # citação
        texto = re.sub(r'<[^>]+>', '', texto).strip()                  # HTML solto
        if texto:
            saida.append((eh_topico, nivel, texto))
    return saida


def _altura_texto(paragrafos, largura, tamanho):
    linhas = sum(_linhas_estimadas(t, largura - Inches(0.35 * (n + 1)), tamanho) for _, n, t in paragrafos)
    return Pt(linhas * tamanho * 1.22 + len(paragrafos) * tamanho * 0.35)


def _desenhar_texto(slide, paragrafos, esquerda, topo, largura, altura, tamanho, m):
    tf = _caixa(slide, esquerda, topo, largura, altura)
    for i, (eh_topico, nivel, texto) in enumerate(paragrafos):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.line_spacing = 1.12
        p.space_after = Pt(tamanho * 0.35)
        p.level = nivel
        if eh_topico:
            marcador = p.add_run()
            marcador.text = ('•' if nivel == 0 else '–') + '  '
            f = marcador.font
            f.size, f.name, f.bold = Pt(tamanho), m['fonte'], True
            f.color.rgb = _cor(m['destaque'])
        for trecho_texto, estilo in _trechos(texto):
            r = p.add_run()
            r.text = trecho_texto
            f = r.font
            f.size = Pt(tamanho)
            f.color.rgb = _cor(m['texto'])
            f.bold = estilo == 'negrito'
            f.name = FONTE_CODIGO if estilo == 'codigo' else m['fonte']


# ---------------------------------------------------------------------- código
def _estilo_token(tipo):
    for base, cor, negrito, italico in CORES_SINTAXE:
        if tipo in base:
            return cor, negrito, italico
    return COD_TEXTO, False, False


def _linhas_coloridas(codigo, linguagem):
    """Uma lista de linhas, cada uma [(texto, cor, negrito, itálico)], coloridas pelo Pygments."""
    try:
        lexer = get_lexer_by_name(linguagem, stripnl=False, ensurenl=False)
    except ClassNotFound:
        lexer = TextLexer(stripnl=False, ensurenl=False)
    linhas, atual = [], []
    for tipo, valor in lexer.get_tokens(codigo.expandtabs(4)):
        partes = valor.split('\n')
        for k, parte in enumerate(partes):
            if k:
                linhas.append(atual)
                atual = []
            if parte:
                atual.append((parte, *_estilo_token(tipo)))
    linhas.append(atual)
    while len(linhas) > 1 and not linhas[-1]:
        linhas.pop()
    return linhas


_COD_INTERNA = Inches(0.12)    # folga interna (topo/base e à direita)
_COD_BARRA = Pt(3)


def _medidas_codigo(codigo, largura, tamanho):
    linhas = codigo.split('\n')
    digitos = len(str(len(linhas)))
    calha = Pt(tamanho * 0.6 * (digitos + 1.6))                       # coluna dos números
    largura_codigo = largura - _COD_BARRA - calha - _COD_INTERNA * 2
    total = sum(_linhas_estimadas(l.expandtabs(4) or ' ', largura_codigo, tamanho, 0.6) for l in linhas)
    return digitos, calha, largura_codigo, Pt(total * tamanho * 1.35) + _COD_INTERNA * 2


def _desenhar_codigo(slide, linguagem, codigo, esquerda, topo, largura, tamanho):
    digitos, calha, largura_codigo, altura = _medidas_codigo(codigo, largura, tamanho)
    _retangulo(slide, esquerda, topo, largura, altura, COD_FUNDO)
    _retangulo(slide, esquerda, topo, _COD_BARRA, altura, COD_BARRA)
    # Fio entre os números e o código
    x_fio = esquerda + _COD_BARRA + Pt(tamanho * 0.6 * (digitos + 0.7))
    fio = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, x_fio, topo + _COD_INTERNA, x_fio, topo + altura - _COD_INTERNA)
    fio.line.color.rgb = _cor(COD_FIO)
    fio.line.width = Pt(0.75)

    # Uma caixa só, com recuo pendente: o número fica na margem e, se a linha de código
    # quebrar, a continuação alinha depois do número (como na impressão)
    tf = _caixa(slide, esquerda + _COD_BARRA + Pt(tamanho * 0.3), topo + _COD_INTERNA,
                largura - _COD_BARRA - Pt(tamanho * 0.3) - _COD_INTERNA, altura - _COD_INTERNA * 2)
    for n, linha in enumerate(_linhas_coloridas(codigo, linguagem), start=1):
        p = tf.paragraphs[0] if n == 1 else tf.add_paragraph()
        p.line_spacing = Pt(tamanho * 1.35)
        ppr = p._p.get_or_add_pPr()
        ppr.set('marL', str(int(calha - Pt(tamanho * 0.3))))
        ppr.set('indent', str(-int(calha - Pt(tamanho * 0.3))))
        rn = p.add_run()
        rn.text = str(n).rjust(digitos) + '\t'
        rn.font.size, rn.font.name = Pt(tamanho), FONTE_CODIGO
        rn.font.color.rgb = _cor(COD_NUM)
        for texto, cor, negrito, italico in linha:
            r = p.add_run()
            r.text = texto
            f = r.font
            f.size, f.name, f.bold, f.italic = Pt(tamanho), FONTE_CODIGO, negrito, italico
            f.color.rgb = _cor(cor)
    return altura


# ---------------------------------------------------------------------- imagens
def _arquivo_imagem(src):
    """(arquivo em memória, largura, altura) de uma imagem do próprio site, ou None."""
    from PIL import Image

    caminho = unquote(src.split('?')[0].split('#')[0])
    media_url = settings.MEDIA_URL if settings.MEDIA_URL.startswith('/') else '/' + settings.MEDIA_URL
    static_url = settings.STATIC_URL if settings.STATIC_URL.startswith('/') else '/' + settings.STATIC_URL
    if caminho.startswith(media_url):
        raiz = os.path.realpath(settings.MEDIA_ROOT)
        arquivo = os.path.realpath(os.path.join(raiz, caminho[len(media_url):]))
        if not arquivo.startswith(raiz + os.sep):          # nada fora da pasta de mídia
            return None
    elif caminho.startswith(static_url):
        arquivo = finders.find(caminho[len(static_url):])
    else:
        return None                                        # externa (http...) ou caminho desconhecido
    if not arquivo or not os.path.isfile(arquivo):
        return None
    try:
        with Image.open(arquivo) as img:
            largura, altura = img.size
            if img.format in _FORMATOS_PPTX:
                with open(arquivo, 'rb') as f:
                    return io.BytesIO(f.read()), largura, altura
            convertida = io.BytesIO()                      # webp e outros: converte para PNG
            img.convert('RGBA').save(convertida, 'PNG')
            convertida.seek(0)
            return convertida, largura, altura
    except Exception:
        return None


def _desenhar_imagens(slide, imagens, esquerda, topo, largura, altura):
    if not imagens:
        return
    vaga = (altura - ESPACO * (len(imagens) - 1)) / len(imagens)
    medidas = []
    for arquivo, w, h in imagens:
        escala = min(largura / w, vaga / h)
        medidas.append((arquivo, int(w * escala), int(h * escala)))
    total = sum(h for _, _, h in medidas) + ESPACO * (len(medidas) - 1)
    y = topo + max(0, (altura - total) / 2)
    for arquivo, w, h in medidas:
        slide.shapes.add_picture(arquivo, int(esquerda + (largura - w) / 2), int(y), w, h)
        y += h + ESPACO


# ---------------------------------------------------------------------- montagem do slide
def _montar_corpo(slide, corpo, m):
    blocos = _blocos(corpo)
    imagens = [img for tipo, *dados in blocos if tipo == 'imagem' for img in [_arquivo_imagem(dados[0])] if img]
    fluxo = [b for b in blocos if b[0] in ('texto', 'codigo')]
    fluxo = [('texto', _paragrafos(b[1])) if b[0] == 'texto' else b for b in fluxo]
    fluxo = [b for b in fluxo if b[0] == 'codigo' or b[1]]

    util = LARGURA - 2 * MARGEM
    if imagens and fluxo:
        largura_fluxo = int(util * 0.56)
        esq_img = MARGEM + largura_fluxo + Inches(0.35)
        _desenhar_imagens(slide, imagens, esq_img, AREA_TOPO, LARGURA - MARGEM - esq_img, AREA_ALTURA)
    elif imagens:
        _desenhar_imagens(slide, imagens, MARGEM, AREA_TOPO, util, AREA_ALTURA)
        return
    else:
        largura_fluxo = util

    def alturas(fator):
        return [(_altura_texto(b[1], largura_fluxo, TEXTO_PT * fator) if b[0] == 'texto'
                 else _medidas_codigo(b[2], largura_fluxo, CODIGO_PT * fator)[3]) for b in fluxo]

    # Reduz as fontes até caber (ou até o mínimo legível)
    fator = 1.0
    while fator > MIN_FATOR and sum(alturas(fator)) + ESPACO * (len(fluxo) - 1) > AREA_ALTURA:
        fator = round(fator - 0.05, 2)
    y = AREA_TOPO
    for bloco, h in zip(fluxo, alturas(fator)):
        if bloco[0] == 'texto':
            _desenhar_texto(slide, bloco[1], MARGEM, y, largura_fluxo, h, TEXTO_PT * fator, m)
        else:
            h = _desenhar_codigo(slide, bloco[1], bloco[2], MARGEM, y, largura_fluxo, CODIGO_PT * fator)
        y += h + ESPACO


def criar_apresentacao(titulo_aula, conteudo_markdown, modelo=MODELO_PADRAO, subtitulo=None):
    m = modelo_slides(modelo)
    prs = Presentation()
    prs.slide_width, prs.slide_height = LARGURA, ALTURA
    util = LARGURA - 2 * MARGEM

    # Capa
    capa = prs.slides.add_slide(prs.slide_layouts[0])
    _fundo(capa, m['capa_fundo'])
    titulo, sub = capa.shapes.title, capa.placeholders[1]
    _posicionar(titulo, MARGEM, Inches(2.2), util, Inches(1.8))
    _posicionar(sub, MARGEM, Inches(4.15), util, Inches(1.0))
    titulo.text = titulo_aula
    sub.text = subtitulo or 'Material de apoio gerado automaticamente'
    _estilizar(titulo, 44, m['capa_titulo'], m['fonte'], negrito=True)
    _estilizar(sub, 22, m['capa_sub'], m['fonte'])
    _retangulo(capa, (LARGURA - Inches(2)) // 2, Inches(4.0), Inches(2), Inches(0.07), m['destaque'])

    # Conteúdo: título (layout "Somente título") + blocos de texto, código e imagens
    for titulo_slide, corpo in dividir_slides(conteudo_markdown):
        slide = prs.slides.add_slide(prs.slide_layouts[5])
        _fundo(slide, m['fundo'])
        t = slide.shapes.title
        _posicionar(t, MARGEM, Inches(0.45), util, Inches(1.1))
        t.text = titulo_slide
        t.text_frame.paragraphs[0].alignment = 1   # esquerda
        _estilizar(t, 36, m['titulo'], m['fonte'], negrito=True)
        _retangulo(slide, MARGEM, Inches(1.58), Inches(1.6), Inches(0.07), m['destaque'])
        _montar_corpo(slide, corpo, m)

    return prs
