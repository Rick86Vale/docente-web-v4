# academico/templatetags/impressao_extras.py
from django import template
from django.utils.safestring import mark_safe

register = template.Library()

_SEGUROS = set(" .,;:!?()-_/+*#%@=[]{}|~^$")


@register.filter(name='css_texto')
def css_texto(valor, limite=70):
    """Texto para usar em `content: "..."` de CSS (cabeçalho/rodapé da impressão).

    Letras (inclusive acentuadas), números e pontuação comum ficam como estão; qualquer outro
    caractere (aspas, barra invertida, <, >, emojis...) vira escape hexadecimal de CSS, o que
    impede fechar a string ou a tag <style>.
    """
    texto = " ".join(str(valor or "").split())
    limite = int(limite)
    if len(texto) > limite:
        texto = texto[:limite - 1].rstrip() + "…"
    saida = []
    for ch in texto:
        if ch.isalnum() or ch in _SEGUROS:
            saida.append(ch)
        else:
            saida.append("\\%X " % ord(ch))
    return mark_safe('"' + "".join(saida) + '"')
