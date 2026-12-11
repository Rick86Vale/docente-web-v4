# Path: questoes/caderno.py
"""Seleção e agrupamento das questões do "caderno de questões" de uma disciplina.

Entram as questões da disciplina que têm capítulo: o campo `aula` preenchido ou, nas questões
antigas sem esse campo, o tema igual ao título de uma aula da disciplina. Saem agrupadas pela
ordem das aulas e numeradas de 1 a N no caderno inteiro.
"""
import re
import string

from .models import Questao


def normalizar(texto):
    """Compara títulos ignorando maiúsculas, espaços repetidos e pontuação nas pontas."""
    return re.sub(r"\s+", " ", (texto or "")).strip(" .:-—").casefold()


def letra(indice):
    return string.ascii_uppercase[indice] if indice < 26 else str(indice + 1)


def montar_caderno(disciplina, aulas):
    """Recebe as aulas já numeradas (exportacao.numerar_capitulos) e devolve
    (capitulos, total): cada capítulo é a aula com .ancora, .itens, .primeira e .ultima."""
    por_titulo = {normalizar(a.titulo): a for a in aulas}
    por_pk = {a.pk: a for a in aulas}
    for aula in aulas:
        aula.itens = []

    questoes = (Questao.objects.filter(disciplina=disciplina)
                .prefetch_related('alternativas').order_by('data_criacao', 'pk'))
    for q in questoes:
        aula = por_pk.get(q.aula_id) if q.aula_id else por_titulo.get(normalizar(q.tema))
        if aula is not None:
            q.alternativas_lista = list(q.alternativas.all())
            aula.itens.append(q)

    capitulos, numero = [], 0
    for n, aula in enumerate((a for a in aulas if a.itens), start=1):
        aula.ancora = f"cq-{n}"
        aula.primeira = numero + 1
        for q in aula.itens:
            numero += 1
            q.numero = numero
            q.letra_correta = ""
            for i, alt in enumerate(q.alternativas_lista):
                alt.letra = letra(i)
                if alt.correta and not q.letra_correta:
                    q.letra_correta = (alt.texto or "").strip().capitalize() if q.tipo == 'CERTO_ERRADO' else alt.letra
        aula.ultima = numero
        capitulos.append(aula)
    return capitulos, numero
