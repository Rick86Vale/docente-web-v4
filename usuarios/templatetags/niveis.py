# Path: usuarios/templatetags/niveis.py
"""{% load niveis %} · {{ outro_usuario|nivel_css }}: classe de nível de qualquer usuário (static/css/niveis.css)."""
from django import template

from usuarios.context_processors import nivel_do_usuario

register = template.Library()


@register.filter
def nivel_css(user):
    return nivel_do_usuario(user)['nivel_css'] if user else ''


@register.filter
def nivel_nome(user):
    return nivel_do_usuario(user)['nivel_nome'] if user else ''
