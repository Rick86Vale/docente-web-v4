# indicadores/templatetags/tamanhos.py
"""{% load tamanhos %} · {{ bytes|tam }}: tamanho legível (KB, MB, GB); zero vira "—"."""
from django import template
from django.template.defaultfilters import filesizeformat

register = template.Library()


@register.filter
def tam(valor):
    try:
        return filesizeformat(valor) if valor and float(valor) > 0 else '—'
    except (TypeError, ValueError):
        return '—'
