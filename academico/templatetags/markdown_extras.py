# academico/templatetags/markdown_extras.py

import re

from django import template
import markdown
from django.utils.safestring import mark_safe

from academico.sanitizacao import limpar_html

register = template.Library()

# Cada linha de código vira <span class="ln"><span class="linenos">N</span>código</span>:
# o número fica junto da própria linha (e não numa coluna separada de tabela), então, quando
# uma linha longa quebra (impressão/celular), a numeração continua alinhada.
_LINHA_COM_ID = re.compile(r'<span id="ln-\d+">')

# --------------------------------------------------------------------------------------
# Detecção da linguagem dos blocos ``` sem linguagem informada.
# O palpite automático do Pygments erra muito em trechos curtos (Java vira "Scilab",
# "Verilog"...; Python vira "Perl6"), deixando o código sem cores. Estas regras cobrem as
# linguagens usadas nas aulas; quem quiser forçar uma linguagem continua podendo escrever
# ```java, ```python etc.
# --------------------------------------------------------------------------------------
_ABRE_CERCA = re.compile(r'^(?P<ind>[ \t]{0,3})(?P<cerca>`{3,}|~{3,})(?P<info>.*)$')

_M = re.MULTILINE
_REGRAS = [
    ('console', re.compile(r'^\s*\$ \w', _M)),
    ('html', re.compile(r'\A\s*<(!DOCTYPE|[a-zA-Z][\w-]*)[^>]*>', re.I)),
    ('arduino', re.compile(r'#include\s*[<"]|\bvoid\s+(setup|loop)\s*\(|\b(pinMode|digitalWrite|analogRead|Serial\.begin)\b')),
    ('csharp', re.compile(r'\bConsole\.Write|\busing\s+System\b|\bnamespace\s+\w+')),
    ('java', re.compile(r'\b(public|private|protected)\s+(static\s+)?[\w<>\[\]]+\s|\bSystem\.out\.|\bclass\s+\w+\s*(extends|implements|\{)'
                        r'|\bnew\s+[A-Z]\w*\s*\(|\bthis\.\w+|\bvoid\s+\w+\s*\(|\bString\s+\w+|\bint\s+\w+\s*[=;]')),
    ('python', re.compile(r'^\s*(def\s+\w+\s*\(.*\)\s*:|import\s+\w+|from\s+[\w.]+\s+import\b|class\s+\w+.*:\s*$|elif\b|print\()|\bself\.|\b\w+=[\'"\[]', _M)),
    ('sql', re.compile(r'\b(SELECT\s.+\sFROM|INSERT\s+INTO|CREATE\s+TABLE|UPDATE\s+\w+\s+SET|DELETE\s+FROM)\b', re.I | re.S)),
    # Pseudocódigo em português (Classe/Algoritmo/Escreva...): o realce de Java colore
    # comentários, textos e números de forma adequada.
    ('java', re.compile(r'\b(Classe|Algoritmo|In[ií]cio|Fim\w*|Escreva|Leia|Inteiro|Caractere|L[oó]gico|M[eé]todo|Procedimento|Fun[cç][aã]o|Retorne|nova?)\b')),
    # Comandos curtos no estilo Java/C (ex.: "mario.pular();")
    ('java', re.compile(r';\s*$', _M)),
    ('markdown', re.compile(r'^\s*\|.*\|\s*$|^#{1,6}\s|^\s*[-*]\s', _M)),
]


def _detectar_linguagem(codigo):
    for lang, regra in _REGRAS:
        if regra.search(codigo):
            return lang
    return 'text'


def _rotular_blocos_sem_linguagem(texto):
    """Acrescenta a linguagem detectada às cercas ``` que não informam nenhuma."""
    linhas = texto.split('\n')
    i = 0
    while i < len(linhas):
        m = _ABRE_CERCA.match(linhas[i].rstrip('\r'))
        if not m:
            i += 1
            continue
        cerca = m.group('cerca')
        fecha = re.compile(r'^[ \t]{0,3}' + re.escape(cerca[0]) + '{' + str(len(cerca)) + r',}\s*$')
        j = i + 1
        while j < len(linhas) and not fecha.match(linhas[j].rstrip('\r')):
            j += 1
        if not m.group('info').strip():
            codigo = '\n'.join(linhas[i + 1:j])
            linhas[i] = m.group('ind') + cerca + _detectar_linguagem(codigo) + ('\r' if linhas[i].endswith('\r') else '')
        i = j + 1
    return '\n'.join(linhas)


@register.filter(name='markdown')
def markdown_filter(value):
    md = markdown.Markdown(extensions=['extra', 'codehilite', 'nl2br'],
                           extension_configs={
                               'codehilite': {
                                   'guess_lang': False,   # a linguagem vem de _rotular_blocos_sem_linguagem
                                   'linenos': 'inline',   # número no início de cada linha
                                   'linespans': 'ln',     # cada linha em um <span> próprio
                               }
                           })
    html = md.convert(_rotular_blocos_sem_linguagem(value or ""))
    # O Pygments numera os spans com id (repetidos entre blocos); classe mantém o HTML válido.
    # limpar_html: o HTML escrito à mão no Markdown não pode levar scripts para alunos e administração.
    return mark_safe(limpar_html(_LINHA_COM_ID.sub('<span class="ln">', html)))

@register.simple_tag
def pygments_css():
    # Retornamos vazio para que o Pygments não injete CSS conflituoso
    return ""
