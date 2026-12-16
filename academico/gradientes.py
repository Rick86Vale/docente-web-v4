# academico/gradientes.py
"""Padrão de cores (gradiente) de cada disciplina.

Guardado em Disciplina.gradiente como {"angulo": 135, "cores": ["#hex", "#hex", "#hex"]}.
Todas as combinações têm contraste suficiente para texto branco por cima (WCAG AA, texto normal).
Na criação, a disciplina recebe uma paleta que o professor ainda não usa; acabadas as paletas
prontas, gera uma nova (determinística) variando o matiz pelo "ângulo de ouro".
"""
import colorsys
import re

# Paletas prontas: cores escuras e saturadas, harmoniosas (vizinhas no círculo cromático)
PALETAS = [
    (135, ('#1d4ed8', '#4338ca', '#6d28d9')),   # azul → índigo → violeta (o do sistema)
    (135, ('#047857', '#0f766e', '#155e75')),   # esmeralda → petróleo
    (135, ('#be123c', '#9d174d', '#6b21a8')),   # carmim → vinho → púrpura
    (135, ('#b45309', '#c2410c', '#b91c1c')),   # âmbar → laranja queimado → vermelho
    (135, ('#0369a1', '#1e40af', '#312e81')),   # céu → azul → noite
    (135, ('#7e22ce', '#a21caf', '#be185d')),   # roxo → magenta → framboesa
    (135, ('#15803d', '#047857', '#0e7490')),   # verde → esmeralda → ciano
    (135, ('#9a3412', '#9f1239', '#701a75')),   # ferrugem → rubi → ameixa
    (135, ('#0e7490', '#0369a1', '#4338ca')),   # ciano → céu → índigo
    (135, ('#4d7c0f', '#15803d', '#0f766e')),   # oliva → verde → petróleo
    (135, ('#6d28d9', '#4338ca', '#1e3a8a')),   # violeta → índigo → marinho
    (135, ('#c2410c', '#be123c', '#86198f')),   # laranja → carmim → fúcsia escuro
    (135, ('#334155', '#1e293b', '#0f172a')),   # grafite
    (135, ('#a16207', '#b45309', '#9a3412')),   # mostarda → âmbar → ferrugem
    (135, ('#0f766e', '#115e59', '#1e3a8a')),   # petróleo → marinho
    (135, ('#9d174d', '#831843', '#4c1d95')),   # amora → violeta profundo
]

_HEX = re.compile(r'^#[0-9a-fA-F]{6}$')


def _chave(g):
    return (int(g['angulo']), tuple(c.lower() for c in g['cores']))


def _como_dict(angulo, cores):
    return {'angulo': angulo, 'cores': list(cores)}


def gerado(n):
    """n-ésimo gradiente gerado (além das paletas prontas): matiz pelo ângulo de ouro, 3 tons escuros."""
    matiz = (n * 137.508) % 360
    cores = []
    for desvio, luz in ((0, .34), (18, .30), (38, .27)):
        while True:   # escurece até o texto branco ter contraste >= 4,6:1 (amarelos/verdes claros)
            r, g, b = colorsys.hls_to_rgb(((matiz + desvio) % 360) / 360, luz, .72)
            cor = '#%02x%02x%02x' % (round(r * 255), round(g * 255), round(b * 255))
            if contraste_com_branco(cor) >= 4.6 or luz <= .12:
                break
            luz -= .02
        cores.append(cor)
    return _como_dict(135, cores)


def contraste_com_branco(cor):
    canais = [int(cor[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    canais = [c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4 for c in canais]
    return 1.05 / (.2126 * canais[0] + .7152 * canais[1] + .0722 * canais[2] + .05)


def escolher(usados_professor, usados_geral=()):
    """Primeira paleta que o professor ainda não usa (desempate: a menos usada no sistema).
    Esgotadas as prontas, gera uma nova que também não esteja em uso pelo professor."""
    meus = {_chave(g) for g in usados_professor if valido(g)}
    contagem = {}
    for g in usados_geral:
        if valido(g):
            contagem[_chave(g)] = contagem.get(_chave(g), 0) + 1
    livres = [p for p in PALETAS if _chave(_como_dict(*p)) not in meus]
    if livres:
        ang, cores = min(livres, key=lambda p: (contagem.get(_chave(_como_dict(*p)), 0), PALETAS.index(p)))
        return _como_dict(ang, cores)
    n = len(meus)
    while True:
        g = gerado(n)
        if _chave(g) not in meus:
            return g
        n += 1


def valido(g):
    return (isinstance(g, dict) and isinstance(g.get('cores'), list) and 2 <= len(g['cores']) <= 3
            and all(isinstance(c, str) and _HEX.match(c) for c in g['cores'])
            and isinstance(g.get('angulo'), int) and not isinstance(g.get('angulo'), bool) and 0 <= g['angulo'] <= 360)


def normalizar(g):
    """Gradiente vindo de fora (importação): cópia limpa ou None se inválido."""
    if isinstance(g, dict) and isinstance(g.get('angulo'), float) and g['angulo'].is_integer():
        g = {**g, 'angulo': int(g['angulo'])}
    return _como_dict(g['angulo'], [c.lower() for c in g['cores']]) if valido(g) else None


def mesmo(a, b):
    return valido(a) and valido(b) and _chave(a) == _chave(b)


def css(g):
    """linear-gradient(...) pronto para o style; usa o do sistema se faltar."""
    if not valido(g):
        g = _como_dict(*PALETAS[0])
    return f"linear-gradient({g['angulo']}deg, {', '.join(g['cores'])})"


def cor_base(g):
    """Cor do meio (para bordas/acentos discretos)."""
    if not valido(g):
        g = _como_dict(*PALETAS[0])
    return g['cores'][len(g['cores']) // 2]
