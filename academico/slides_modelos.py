"""Modelos visuais dos slides gerados a partir das aulas.

Cada disciplina guarda um modelo padrão (Disciplina.modelo_slides), usado em todos os
slides das suas aulas: tanto no preview da página "Customizar slides" quanto no .pptx.
Cores em hexadecimal (sem #). Para criar um modelo novo basta acrescentar uma entrada.
"""

MODELO_PADRAO = 'classico'

MODELOS_SLIDES = {
    'classico': {
        'nome': 'Clássico',
        'descricao': 'Fundo branco e títulos em verde (visual original).',
        'fundo': 'FFFFFF', 'titulo': '16AC75', 'texto': '323232', 'destaque': '16AC75',
        'capa_fundo': 'FFFFFF', 'capa_titulo': '16AC75', 'capa_sub': '64748B',
        'fonte': 'Calibri', 'fonte_css': 'Calibri, Carlito, "Segoe UI", Arial, sans-serif',
    },
    'docente': {
        'nome': 'Docente Web',
        'descricao': 'Capa em índigo e títulos na cor do site.',
        'fundo': 'FFFFFF', 'titulo': '3730A3', 'texto': '334155', 'destaque': '6D28D9',
        'capa_fundo': '3730A3', 'capa_titulo': 'FFFFFF', 'capa_sub': 'C7D2FE',
        'fonte': 'Calibri', 'fonte_css': 'Calibri, Carlito, "Segoe UI", Arial, sans-serif',
    },
    'noturno': {
        'nome': 'Noturno',
        'descricao': 'Fundo azul-escuro com títulos em âmbar: bom para salas escuras.',
        'fundo': '0F172A', 'titulo': 'FBBF24', 'texto': 'E2E8F0', 'destaque': 'F59E0B',
        'capa_fundo': '020617', 'capa_titulo': 'FBBF24', 'capa_sub': 'CBD5E1',
        'fonte': 'Calibri', 'fonte_css': 'Calibri, Carlito, "Segoe UI", Arial, sans-serif',
    },
    'quadro': {
        'nome': 'Quadro-negro',
        'descricao': 'Verde de lousa com texto claro e destaques em amarelo.',
        'fundo': '1F3A2E', 'titulo': 'FDE68A', 'texto': 'F1F5F9', 'destaque': 'FDE68A',
        'capa_fundo': '183026', 'capa_titulo': 'FDE68A', 'capa_sub': 'D1FAE5',
        'fonte': 'Trebuchet MS', 'fonte_css': '"Trebuchet MS", "Segoe UI", Arial, sans-serif',
    },
    'minimalista': {
        'nome': 'Minimalista',
        'descricao': 'Preto e branco, tipografia serifada e muito espaço.',
        'fundo': 'FAFAF9', 'titulo': '111827', 'texto': '374151', 'destaque': '111827',
        'capa_fundo': 'FAFAF9', 'capa_titulo': '111827', 'capa_sub': '6B7280',
        'fonte': 'Georgia', 'fonte_css': 'Georgia, "Times New Roman", serif',
    },
}

ESCOLHAS_MODELO_SLIDES = [(chave, m['nome']) for chave, m in MODELOS_SLIDES.items()]


def modelo_slides(chave):
    """Modelo pela chave; se não existir (ex.: modelo removido), devolve o padrão."""
    return MODELOS_SLIDES.get(chave) or MODELOS_SLIDES[MODELO_PADRAO]
