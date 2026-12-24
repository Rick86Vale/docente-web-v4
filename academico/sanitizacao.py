# Path: academico/sanitizacao.py
"""
Limpeza do HTML gerado a partir do Markdown (aulas, slides, tutoriais, avisos, impressão).

O Markdown aceita HTML escrito à mão (tabelas, figuras, <div style=...>), o que é útil para o
professor, mas também deixaria passar <script>, onclick=, javascript: etc. Como os textos são
vistos por alunos e pela administração, todo HTML sai por aqui antes de ir para a página:
ficam só as tags, os atributos e as propriedades de CSS da lista abaixo.
"""
import nh3

TAGS = set(nh3.ALLOWED_TAGS) | {'figure', 'figcaption', 'details', 'summary', 'kbd', 'mark', 'q', 'cite',
                                 'small', 'sub', 'sup', 'span', 'div', 'abbr'}

# Valem para qualquer tag
_GERAIS = {'class', 'id', 'style', 'title', 'align', 'valign', 'width', 'height', 'border', 'lang', 'dir'}

ATRIBUTOS = {
    '*': _GERAIS,
    'a': {'href', 'target', 'hreflang'},
    'img': {'src', 'alt', 'loading'},
    'td': {'colspan', 'rowspan', 'headers'},
    'th': {'colspan', 'rowspan', 'headers', 'scope'},
    'ol': {'start', 'type'},
    'col': {'span'},
    'colgroup': {'span'},
    'q': {'cite'},
    'blockquote': {'cite'},
    'del': {'cite', 'datetime'},
    'ins': {'cite', 'datetime'},
    'time': {'datetime'},
    'details': {'open'},
}

# CSS permitido nos atributos style (sem position, que permitiria cobrir a página inteira)
PROPRIEDADES_CSS = {
    'color', 'background', 'background-color', 'border', 'border-top', 'border-right', 'border-bottom',
    'border-left', 'border-color', 'border-style', 'border-width', 'border-collapse', 'border-spacing',
    'border-radius', 'box-shadow', 'margin', 'margin-top', 'margin-right', 'margin-bottom', 'margin-left',
    'padding', 'padding-top', 'padding-right', 'padding-bottom', 'padding-left', 'width', 'min-width',
    'max-width', 'height', 'min-height', 'max-height', 'display', 'flex', 'flex-wrap', 'flex-direction',
    'align-items', 'justify-content', 'gap', 'float', 'clear', 'vertical-align', 'text-align',
    'text-decoration', 'font-size', 'font-weight', 'font-style', 'font-family', 'line-height',
    'white-space', 'overflow', 'overflow-x', 'overflow-y', 'list-style', 'list-style-type', 'opacity',
}

ESQUEMAS_URL = {'http', 'https', 'mailto', 'tel'}


def limpar_html(html):
    """HTML seguro para exibir: remove scripts, eventos (onclick...), javascript: e CSS fora da lista."""
    return nh3.clean(
        html or "",
        tags=TAGS,
        attributes=ATRIBUTOS,
        url_schemes=ESQUEMAS_URL,
        filter_style_properties=PROPRIEDADES_CSS,
        link_rel="noopener noreferrer",
        strip_comments=True,
    )
