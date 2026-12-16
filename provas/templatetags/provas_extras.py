"""Tags da impressão de provas."""
import os

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()


def _svg_segno(texto):
    import segno
    return segno.make(texto, error='m', micro=False).svg_inline(scale=1, border=0, omitsize=True, dark='#000')


def _svg_qrcode(texto):
    import qrcode
    import qrcode.image.svg
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=0,
                       image_factory=qrcode.image.svg.SvgPathImage)
    qr.add_data(texto)
    qr.make(fit=True)
    svg = qr.make_image().to_string(encoding='unicode')
    return svg[svg.index('<svg'):]


@register.simple_tag
def qr_svg(texto):
    """QR Code em SVG (escala com o CSS). Usa segno ou qrcode, o que estiver instalado;
    sem nenhum dos dois devolve '' e o template mostra o código escrito (fallback)."""
    for gerar in (_svg_segno, _svg_qrcode):
        try:
            return mark_safe(gerar(texto))
        except ImportError:
            continue
        except Exception:   # biblioteca presente mas falhou: segue para o fallback
            continue
    return ''


@register.simple_tag
def bolha(preenchida=False):
    return format_html('<i class="bolha{}" aria-hidden="true"></i>', ' cheia' if preenchida else '')


@register.simple_tag
def static_v(caminho):
    """Como {% static %}, com ?v=<modificação do arquivo>: depois de uma atualização o navegador
    baixa o JS/CSS novo em vez de reaproveitar o do cache (o runserver não manda Cache-Control)."""
    url = static(caminho)
    arquivo = finders.find(caminho)
    try:
        return f"{url}?v={int(os.path.getmtime(arquivo))}" if arquivo else url
    except OSError:
        return url
