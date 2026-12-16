# academico/impressao_visual.py
"""Central de Impressão: padrão visual e capa da apostila e do caderno de questões.

- Paleta: sai do gradiente da disciplina (o mesmo da lista de disciplinas e do topo de
  "Detalhes da disciplina"). Todas as cores das paletas são escuras (contraste com branco),
  então servem para texto sobre o papel e para fundos com texto branco.
- Estilos: aplicados com a mesma classe no <body> da apostila e do caderno
  (static/css/impressao-visual.css). Decorações que precisam sair em TODAS as páginas do PDF
  (listras na borda, ondas no rodapé) vão nas caixas de margem do @page, que o Chrome imprime
  em cada página; a capa (página "capa", sem margens) não as recebe.
- Capa: instituição e turma opcionais; sem escolha, os detalhes ficam como sempre foram.
"""
from urllib.parse import quote, urlencode

from . import gradientes, icones

ESTILOS = [
    ('gradiente', 'Gradiente da disciplina', 'Capa inteira com o gradiente da disciplina; páginas limpas.'),
    ('capa_clara', 'Capa clara', 'Mais área branca na capa: o gradiente fica numa faixa no alto.'),
    ('listras', 'Listras', 'Listras diagonais nas cores da disciplina na capa e na borda das páginas.'),
    ('ondas', 'Ondas', 'Ondas nas cores da disciplina na capa e no rodapé das páginas.'),
]
ESTILO_PADRAO = 'gradiente'
CHAVES_ESTILO = {e[0] for e in ESTILOS}


# --------------------------------------------------------------------------- cores
def _rgb(cor):
    return tuple(int(cor[i:i + 2], 16) for i in (1, 3, 5))


def _hex(rgb):
    return '#%02x%02x%02x' % tuple(max(0, min(255, round(c))) for c in rgb)


def misturar(cor, outra, fracao):
    """fracao 0 = cor; 1 = outra."""
    a, b = _rgb(cor), _rgb(outra)
    return _hex(tuple(x + (y - x) * fracao for x, y in zip(a, b)))


def paleta(disciplina):
    g = disciplina.gradiente if gradientes.valido(disciplina.gradiente) else None
    if g is None:
        angulo, cores = gradientes.PALETAS[0]
        g = {'angulo': angulo, 'cores': list(cores)}
    cores = [c.lower() for c in g['cores']]
    c1, c3 = cores[0], cores[-1]
    c2 = cores[len(cores) // 2]
    return {
        'c1': c1, 'c2': c2, 'c3': c3,
        'acento': c2,                                   # títulos, números, fios
        'escuro': misturar(c3, '#000000', .25),         # links e subtítulos
        'claro': misturar(c2, '#ffffff', .86),          # fundos suaves
        'palido': misturar(c2, '#ffffff', .6),          # marcador "vazado"
        'gradiente': gradientes.css(g),
        'angulo': g['angulo'],
    }


def _svg_url(svg):
    return 'url("data:image/svg+xml,' + quote(svg, safe="=:/' ") + '")'


def _onda_svg(p):
    return ("<svg xmlns='http://www.w3.org/2000/svg' width='176' height='12' viewBox='0 0 176 12' "
            "preserveAspectRatio='none'>"
            f"<path d='M0 7 Q 22 1 44 6 T 88 6 T 132 6 T 176 6 V12 H0Z' fill='{p['palido']}'/>"
            f"<path d='M0 9 Q 22 4 44 9 T 88 9 T 132 9 T 176 9 V12 H0Z' fill='{p['c2']}'/></svg>")


def _marca_svg(p):
    """Os quadradinhos ■■□● do cabeçalho, nas cores da disciplina."""
    return ("<svg xmlns='http://www.w3.org/2000/svg' width='30' height='6.5' viewBox='0 0 46 10'>"
            f"<rect x='0' width='10' height='10' rx='2' fill='{p['c1']}'/>"
            f"<rect x='12' width='10' height='10' rx='2' fill='{p['c2']}'/>"
            f"<rect x='24' width='10' height='10' rx='2' fill='{p['palido']}'/>"
            f"<circle cx='41' cy='5' r='5' fill='{p['c3']}'/></svg>")


def visual(disciplina, estilo=ESTILO_PADRAO):
    """Contexto do padrão visual: estilo, paleta, variáveis CSS e trechos para o @page."""
    estilo = estilo if estilo in CHAVES_ESTILO else ESTILO_PADRAO
    p = paleta(disciplina)
    variaveis = (f"--v-c1:{p['c1']};--v-c2:{p['c2']};--v-c3:{p['c3']};--v-acento:{p['acento']};"
                 f"--v-escuro:{p['escuro']};--v-claro:{p['claro']};--v-palido:{p['palido']};"
                 f"--v-grad:{p['gradiente']};--v-onda:{_svg_url(_onda_svg(p))}")
    return {
        'estilo': estilo,
        'nome': dict((e[0], e[1]) for e in ESTILOS)[estilo],
        'paleta': p,
        'variaveis': variaveis,
        'marca_url': _svg_url(_marca_svg(p)),
        'onda_url': _svg_url(_onda_svg(p)),
        'listras_css': (f"repeating-linear-gradient(135deg, {p['c1']} 0 1.6mm, {p['c2']} 1.6mm 3.2mm, "
                        f"#ffffff 3.2mm 4.8mm)"),
    }


# --------------------------------------------------------------------------- ícone
def icone_svg(chave, classe='capa-icone-svg'):
    """<svg> com o desenho do ícone embutido (não depende do sprite: funciona no PDF e no ZIP offline)."""
    import re
    chave = chave if icones.valido(chave) else icones.ICONE_PADRAO
    texto = icones._caminho_sprite().read_text(encoding='utf-8')
    m = re.search(r'<symbol\s+id="ic-' + re.escape(chave) + r'"[^>]*>(.*?)</symbol>', texto, re.S)
    miolo = m.group(1) if m else ''
    return (f'<svg class="{classe}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">{miolo}</svg>')


# --------------------------------------------------------------------------- opções vindas da Central
def turmas_da_disciplina(disciplina):
    return list(disciplina.turmas.filter(professor=disciplina.professor)
                .select_related('instituicao').order_by('nome'))


def instituicoes_disponiveis(disciplina):
    """Instituições das turmas da disciplina; sem nenhuma, as instituições do professor."""
    from .models import Instituicao
    ids = {t.instituicao_id for t in turmas_da_disciplina(disciplina) if t.instituicao_id}
    qs = Instituicao.objects.filter(pk__in=ids) if ids else Instituicao.objects.filter(professor=disciplina.professor)
    return list(qs.order_by('nome'))


def opcoes(request, disciplina):
    """Lê estilo e detalhes da capa da URL (?estilo=&instituicao=<uuid>&turma=<uuid>) e valida.

    Devolve {'visual', 'capa_instituicao', 'capa_turma', 'consulta'}; consulta = os mesmos
    parâmetros prontos para repetir em links (trocar gabarito, rascunhos, voltar à central)."""
    g = request.GET
    estilo = g.get('estilo', ESTILO_PADRAO)
    instituicao = next((i for i in instituicoes_disponiveis(disciplina) if str(i.uuid) == g.get('instituicao')), None) \
        if g.get('instituicao') else None
    turma = next((t for t in turmas_da_disciplina(disciplina) if str(t.uuid) == g.get('turma')), None) \
        if g.get('turma') else None
    v = visual(disciplina, estilo)
    parametros = {'estilo': v['estilo']}
    if instituicao:
        parametros['instituicao'] = str(instituicao.uuid)
    if turma:
        parametros['turma'] = str(turma.uuid)
    return {
        'visual': v,
        'capa_instituicao': instituicao.nome if instituicao else '',
        'capa_turma': turma.nome if turma else '',
        'consulta': urlencode(parametros),
        'icone_capa': icone_svg(disciplina.icone),
    }


def contexto_padrao(disciplina):
    """Para a apostila do pacote ZIP: estilo padrão, sem instituição/turma escolhidas."""
    return {'visual': visual(disciplina), 'capa_instituicao': '', 'capa_turma': '', 'consulta': '',
            'icone_capa': icone_svg(disciplina.icone)}
