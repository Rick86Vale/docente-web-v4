# academico/icones.py
"""Centro de ícones das disciplinas.

Os ícones são <symbol> SVG num único arquivo estático (static/img/icones-disciplinas.svg): o navegador
baixa o sprite uma vez (poucos KB, em cache) e cada ícone é só um <use href="...#ic-chave">.
Este módulo lê o próprio sprite para montar o catálogo (fonte única: para incluir um ícone, basta
acrescentar o <symbol> no arquivo, com data-nome, data-categoria e data-busca).
"""
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.templatetags.static import static

ARQUIVO = 'img/icones-disciplinas.svg'
ICONE_PADRAO = 'livro'

# Ordem e nomes das categorias no seletor
CATEGORIAS = [
    ('geral', 'Gerais'),
    ('medio', 'Ensino Médio'),
    ('administracao', 'Administração'),
    ('informatica', 'Informática'),
    ('tecnologia', 'Tecnologia'),
    ('linguagens', 'Linguagens e Sistemas'),
    ('robotica', 'Robótica e Eletrônica'),
    ('gastronomia', 'Gastronomia'),
    ('historia', 'Licenciatura em História'),
    ('pedagogia', 'Licenciatura em Pedagogia'),
]

_SIMBOLO = re.compile(r'<symbol\s+([^>]*)>')
_ATRIBUTO = re.compile(r'([\w-]+)="([^"]*)"')


def _sem_acento(texto):
    return ''.join(c for c in unicodedata.normalize('NFD', texto.lower()) if unicodedata.category(c) != 'Mn')


def _caminho_sprite():
    for pasta in settings.STATICFILES_DIRS:
        caminho = Path(pasta) / ARQUIVO
        if caminho.exists():
            return caminho
    from django.contrib.staticfiles import finders
    return Path(finders.find(ARQUIVO))


@lru_cache(maxsize=1)
def catalogo():
    """Lista de {'chave', 'nome', 'categoria', 'categoria_nome', 'busca'} na ordem do sprite."""
    nomes = dict(CATEGORIAS)
    itens = []
    for m in _SIMBOLO.finditer(_caminho_sprite().read_text(encoding='utf-8')):
        a = dict(_ATRIBUTO.findall(m.group(1)))
        if not a.get('id', '').startswith('ic-'):
            continue
        categoria = a.get('data-categoria', 'geral')
        itens.append({
            'chave': a['id'][3:],
            'nome': a.get('data-nome', a['id'][3:]),
            'categoria': categoria,
            'categoria_nome': nomes.get(categoria, categoria),
            'busca': _sem_acento(' '.join([a.get('data-nome', ''), a.get('data-busca', ''), nomes.get(categoria, '')])),
        })
    return itens


def chaves():
    return {i['chave'] for i in catalogo()}


def valido(chave):
    return isinstance(chave, str) and chave in chaves()


def por_categoria():
    """[(chave_categoria, nome, [ícones])] na ordem de CATEGORIAS."""
    grupos = {c: [] for c, _ in CATEGORIAS}
    for i in catalogo():
        grupos.setdefault(i['categoria'], []).append(i)
    nomes = dict(CATEGORIAS)
    return [(c, nomes.get(c, c), itens) for c, itens in grupos.items() if itens]


def url_sprite():
    return static(ARQUIVO)


def nome(chave):
    return next((i['nome'] for i in catalogo() if i['chave'] == chave), '')
