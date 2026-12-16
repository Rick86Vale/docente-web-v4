from django import template
from django.utils.html import format_html

from ..icones import ICONE_PADRAO, url_sprite, valido

register = template.Library()


@register.simple_tag
def icone_disciplina(chave, classe='dc-ic'):
    """<svg> do centro de ícones (sprite em cache). Chave inválida/vazia: ícone padrão (livro)."""
    chave = chave if valido(chave) else ICONE_PADRAO
    return format_html(
        '<svg class="{}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">'
        '<use href="{}#ic-{}"></use></svg>', classe, url_sprite(), chave)
