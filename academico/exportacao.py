# academico/exportacao.py
"""Exportação da disciplina (pacote ZIP) e apostila para impressão.

As imagens das aulas ficam em MEDIA_ROOT (enviadas pelo editor e referenciadas no Markdown
como /media/aulas/arquivo.png, às vezes com o domínio na frente). Este módulo localiza essas
imagens, copia os arquivos para o pacote e reescreve as referências para caminhos relativos,
de modo que o conteúdo funcione fora do sistema, sem internet.

Imagens de sites externos (https://...) continuam como link: o servidor não baixa arquivos de
terceiros por conta própria.
"""

import io
import json
import os
import re
import zipfile
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.text import slugify

# /media/... com ou sem domínio na frente; termina em espaço, aspas, parêntese ou < >
_MEDIA_URL = re.escape(settings.MEDIA_URL.rstrip('/') + '/')
_REF_MEDIA = re.compile(r'(?:https?://[^/\s"\'()<>]+)?(' + _MEDIA_URL + r'[^\s"\'()<>]+)')


def aulas_da_apostila(disciplina, incluir_rascunhos=False):
    aulas = disciplina.aulas.order_by('ordem')
    return aulas if incluir_rascunhos else aulas.filter(publicado=True)


def _arquivo_de_midia(url_media):
    """Caminho do arquivo em MEDIA_ROOT para /media/..., ou None (inexistente ou fora da pasta)."""
    relativo = url_media[len(settings.MEDIA_URL.rstrip('/') + '/'):].split('?')[0].split('#')[0]
    raiz = Path(settings.MEDIA_ROOT).resolve()
    try:
        caminho = (raiz / relativo).resolve()
    except (OSError, ValueError):
        return None
    if raiz not in caminho.parents or not caminho.is_file():
        return None  # bloqueia ../ e links para fora da pasta de mídia
    return caminho


def _mapear_imagens(aulas):
    """{'/media/aulas/x.png': ('imagens/x.png', Path)} para todas as imagens locais usadas."""
    mapa, usados = {}, set()
    for aula in aulas:
        for m in _REF_MEDIA.finditer(aula.conteudo or ''):
            url = m.group(1)
            if url in mapa:
                continue
            caminho = _arquivo_de_midia(url)
            if not caminho:
                continue
            nome, n = caminho.name, 1
            while nome in usados:  # mesmo nome em pastas diferentes
                nome = f"{caminho.stem}-{n}{caminho.suffix}"
                n += 1
            usados.add(nome)
            mapa[url] = (f"imagens/{nome}", caminho)
    return mapa


def _reescrever(texto, mapa, prefixo=''):
    def troca(m):
        destino = mapa.get(m.group(1))
        return prefixo + destino[0] if destino else m.group(0)
    return _REF_MEDIA.sub(troca, texto or '')


def numerar_capitulos(disciplina, aulas):
    """Número de cada aula = posição na disciplina inteira (o mesmo que aparece no site).

    A primeira aula (Apresentação) fica sem número. Como a contagem usa todas as aulas, uma aula
    impressa sozinha, ou uma apostila sem os rascunhos, mantém o mesmo número do site.
    """
    posicao = {pk: i for i, pk in enumerate(disciplina.aulas.order_by('ordem').values_list('pk', flat=True))}
    aulas = list(aulas)
    for aula in aulas:
        aula.capitulo = posicao.get(aula.pk) or None
    return aulas


_TITULO_HTML = re.compile(r'<h([1-4])([^>]*)>(.*?)</h\1>', re.S)


def _texto_puro(html):
    from html import unescape
    return " ".join(unescape(re.sub(r'<[^>]+>', ' ', html)).split())


def preparar_capitulos(disciplina, aulas):
    """Numera as aulas e renderiza o conteúdo para impressão.

    Para cada aula define: .capitulo (None na Apresentação), .ancora, .html (conteúdo já em
    HTML, com âncoras nos tópicos) e .topicos (lista de (ancora, texto) para o sumário).
    Os tópicos são os títulos do nível mais alto usado no conteúdo da aula.
    """
    from .templatetags.markdown_extras import markdown_filter

    aulas = numerar_capitulos(disciplina, aulas)
    for n, aula in enumerate(aulas, start=1):
        aula.ancora = f"cap-{n}"
        html = str(markdown_filter(aula.conteudo or ""))

        # Se o conteúdo começa repetindo o título da aula, não duplica (o título já abre o capítulo)
        primeiro = _TITULO_HTML.search(html)
        if primeiro and not html[:primeiro.start()].strip() and \
                _texto_puro(primeiro.group(3)).casefold() == aula.titulo.strip().casefold():
            html = html[primeiro.end():]

        titulos = list(_TITULO_HTML.finditer(html))
        nivel = min((int(m.group(1)) for m in titulos), default=None)
        aula.topicos, contador = [], 0

        def ancorar(m):
            nonlocal contador
            if int(m.group(1)) != nivel or 'id=' in m.group(2):
                return m.group(0)
            contador += 1
            ancora = f"{aula.ancora}-t{contador}"
            aula.topicos.append((ancora, _texto_puro(m.group(3))))
            return f'<h{m.group(1)}{m.group(2)} id="{ancora}">{m.group(3)}</h{m.group(1)}>'

        aula.html = _TITULO_HTML.sub(ancorar, html) if nivel else html
    return aulas


def metadados_disciplina(disciplina):
    """Instituições e turmas (do próprio professor) em que a disciplina é oferecida."""
    turmas = disciplina.turmas.filter(professor=disciplina.professor).select_related('instituicao').order_by('nome')
    instituicoes = sorted({t.instituicao.nome for t in turmas if t.instituicao_id})
    professor_nome = disciplina.professor.get_full_name() or disciplina.professor.username
    return {
        'professor_nome': professor_nome,
        'instituicoes': instituicoes,
        'turmas': [t.nome for t in turmas],
        # Rodapé das páginas: "Instituição · Disciplina" (ou o professor, se não houver instituição)
        'rodape': " · ".join([instituicoes[0] if instituicoes else professor_nome, disciplina.nome]),
    }


def _css_impressao():
    """CSS de código + editorial, para embutir na versão offline (ZIP)."""
    partes = []
    for nome in ('css/codigo.css', 'css/impressao.css'):
        caminho = finders.find(nome)
        if caminho:
            partes.append(Path(caminho).read_text(encoding='utf-8'))
    return "\n".join(partes)


_MODOS = {'normal': 'normal', 'colunas': 'colunas', 'columns': 'colunas',
          'acessibilidade': 'acessibilidade', 'accessibility': 'acessibilidade'}


def modo_de_impressao(request):
    """normal | colunas | acessibilidade (aceita também os nomes antigos em inglês)."""
    return _MODOS.get(request.GET.get('modo', ''), 'normal')


def contexto_apostila(disciplina, aulas):
    return {
        'disciplina': disciplina,
        'aulas': preparar_capitulos(disciplina, aulas),
        'gerada_em': timezone.localtime(),
        **metadados_disciplina(disciplina),
    }


def gerar_zip_disciplina(disciplina):
    """Pacote ZIP auto-contido da disciplina. Retorna (bytes, nome_do_arquivo)."""
    aulas = list(disciplina.aulas.order_by('ordem').prefetch_related('videos', 'pdfs', 'links_uteis'))
    mapa = _mapear_imagens(aulas)
    pasta = slugify(f"{disciplina.codigo}-{disciplina.nome}")[:80] or 'disciplina'

    dados = {
        'formato': 'docente-web/disciplina',
        'versao': 2,
        'exportado_em': timezone.localtime().isoformat(timespec='seconds'),
        'nome': disciplina.nome,
        'codigo': disciplina.codigo,
        'descricao': disciplina.descricao or '',
        'area': str(disciplina.area) if disciplina.area else '',
        'aulas': [],
    }

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as z:
        for aula in aulas:
            arquivo_md = f"aulas/{aula.ordem:02d}-{slugify(aula.titulo)[:60] or 'aula'}.md"
            dados['aulas'].append({
                'ordem': aula.ordem,
                'titulo': aula.titulo,
                'publicado': aula.publicado,
                'sempre_ultima': aula.sempre_ultima,
                'arquivo': arquivo_md,
                'conteudo': _reescrever(aula.conteudo, mapa),
                'videos': [{'titulo': v.titulo, 'url': v.url} for v in aula.videos.all()],
                'pdfs': [{'titulo': p.titulo, 'url': p.link} for p in aula.pdfs.all()],
                'links': [{'titulo': l.titulo, 'url': l.url} for l in aula.links_uteis.all()],
            })
            # Markdown de cada aula, com as imagens apontando para ../imagens/
            z.writestr(f"{pasta}/{arquivo_md}", f"# {aula.titulo}\n\n" + _reescrever(aula.conteudo, mapa, '../'))

        z.writestr(f"{pasta}/disciplina.json", json.dumps(dados, ensure_ascii=False, indent=2))

        for destino, caminho in mapa.values():
            z.write(caminho, arcname=f"{pasta}/{destino}")

        # Apostila em HTML que abre no navegador sem o sistema (CSS embutido, imagens relativas)
        html = render_to_string('academico/impressao/apostila.html', {
            **contexto_apostila(disciplina, aulas),
            'offline': True,
            'css_embutido': _css_impressao(),
        })
        z.writestr(f"{pasta}/apostila.html", _reescrever(html, mapa))

        ausentes = sorted({m.group(1) for aula in aulas for m in _REF_MEDIA.finditer(aula.conteudo or '')
                           if m.group(1) not in mapa})
        aviso_ausentes = ("\nATENÇÃO: estas imagens citadas nas aulas não existem no servidor e não puderam\n"
                          "ser incluídas (também aparecem quebradas no sistema):\n"
                          + "".join(f"  - {u}\n" for u in ausentes)) if ausentes else ""
        z.writestr(f"{pasta}/LEIA-ME.txt", (
            f"Disciplina: {disciplina.nome} ({disciplina.codigo})\n"
            f"Exportada em {timezone.localtime():%d/%m/%Y %H:%M}\n\n"
            "apostila.html  -> abra no navegador para ler ou imprimir (funciona sem internet)\n"
            "aulas/*.md     -> conteúdo de cada aula em Markdown\n"
            "imagens/       -> imagens usadas nas aulas\n"
            "disciplina.json -> dados estruturados (aulas, vídeos, PDFs e links)\n\n"
            "Imagens de sites externos aparecem como link e dependem desses sites.\n"
            + aviso_ausentes
        ))

    return buffer.getvalue(), f"{pasta}.zip"


# ======================================================================================
# Importação: aceita o pacote .zip gerado acima (com imagens) e o .json antigo.
# ======================================================================================
class ErroImportacao(Exception):
    """Problema no arquivo enviado; a mensagem é exibida ao professor."""


_TAMANHO_MAX_ENVIO = 200 * 1024 * 1024        # arquivo enviado
_TAMANHO_MAX_DESCOMPACTADO = 500 * 1024 * 1024  # proteção contra "zip bomba"
_TAMANHO_MAX_IMAGEM = 25 * 1024 * 1024
_EXTENSOES_IMAGEM = ('.png', '.jpg', '.jpeg', '.gif', '.webp')  # as mesmas do editor de aulas


def _ler_json(conteudo):
    try:
        dados = json.loads(conteudo.decode('utf-8-sig') if isinstance(conteudo, bytes) else conteudo)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ErroImportacao("O arquivo de dados da disciplina não é um JSON válido.")
    if not isinstance(dados, dict) or not isinstance(dados.get('aulas', []), list):
        raise ErroImportacao("O arquivo não tem o formato de uma disciplina exportada pelo sistema.")
    return dados


def _ler_pacote_zip(arquivo):
    """Retorna (dados, {'imagens/x.png': bytes}) de um pacote .zip exportado."""
    try:
        z = zipfile.ZipFile(arquivo)
    except zipfile.BadZipFile:
        raise ErroImportacao("O arquivo .zip está corrompido ou não é um pacote válido.")
    with z:
        membros = [m for m in z.infolist() if not m.is_dir()]
        if sum(m.file_size for m in membros) > _TAMANHO_MAX_DESCOMPACTADO:
            raise ErroImportacao("O pacote descompactado é grande demais para ser importado.")

        # disciplina.json (pacote atual) ou disciplina_<codigo>_dados.json (pacote antigo)
        jsons = [m for m in membros if re.search(r'(^|/)(disciplina\.json|disciplina_[^/]*_dados\.json)$', m.filename)]
        if not jsons:
            raise ErroImportacao("O pacote não contém o arquivo disciplina.json.")
        principal = min(jsons, key=lambda m: m.filename.count('/'))
        raiz = principal.filename.rsplit('/', 1)[0] + '/' if '/' in principal.filename else ''
        dados = _ler_json(z.read(principal))

        imagens = {}
        for m in membros:
            if not m.filename.startswith(raiz + 'imagens/'):
                continue
            relativo = m.filename[len(raiz):]                      # imagens/arquivo.png
            if '/' in relativo[len('imagens/'):] or not relativo.lower().endswith(_EXTENSOES_IMAGEM):
                continue
            if m.file_size > _TAMANHO_MAX_IMAGEM:
                continue
            imagens[relativo] = z.read(m)
    return dados, imagens


def _salvar_imagens(imagens):
    """Valida e grava as imagens em MEDIA/aulas/ com nome aleatório. Retorna ({relativo: url}, [caminhos])."""
    import uuid
    from django.core.files.base import ContentFile
    from django.core.files.storage import default_storage
    from PIL import Image

    urls, salvos = {}, []
    for relativo, conteudo in imagens.items():
        try:
            with Image.open(io.BytesIO(conteudo)) as im:
                im.verify()                      # descarta arquivos que não são imagem de verdade
        except Exception:
            continue
        extensao = os.path.splitext(relativo)[1].lower()
        caminho = default_storage.save(os.path.join('aulas', f"{uuid.uuid4().hex}{extensao}"), ContentFile(conteudo))
        salvos.append(caminho)
        urls[relativo] = default_storage.url(caminho)
    return urls, salvos


def _restaurar_imagens(texto, urls):
    """Troca imagens/x.png (e ../imagens/x.png) pelas URLs das imagens importadas."""
    if not urls or not texto:
        return texto or ''
    def troca(m):
        return m.group(1) + urls.get(m.group(2), m.group(0)[len(m.group(1)):])
    return re.sub(r'(^|[\s("\'=])(?:\.\./)?(imagens/[^\s"\'()<>]+)', troca, texto)


def importar_disciplina_de_arquivo(arquivo, professor, area=None):
    """Cria a disciplina a partir de um .zip (com imagens) ou .json. Retorna (disciplina, resumo)."""
    from django.core.files.storage import default_storage
    from django.db import transaction

    from .models import Aula, Disciplina, LinkUtil, PDF, Video

    if arquivo.size > _TAMANHO_MAX_ENVIO:
        raise ErroImportacao("O arquivo enviado é grande demais (máximo de 200 MB).")

    if zipfile.is_zipfile(arquivo):
        arquivo.seek(0)
        dados, imagens = _ler_pacote_zip(arquivo)
    else:
        arquivo.seek(0)
        dados, imagens = _ler_json(arquivo.read()), {}

    nome = (dados.get('nome') or dados.get('disciplina') or '').strip()[:200]
    if not nome:
        raise ErroImportacao("O arquivo não informa o nome da disciplina.")
    aulas = [a for a in dados.get('aulas', []) if isinstance(a, dict)]

    def _int(valor, padrao):
        try:
            return int(valor)
        except (TypeError, ValueError):
            return padrao

    # Ordena pela ordem original e renumera 1, 2, 3... (evita ordens repetidas no arquivo)
    aulas.sort(key=lambda a: (bool(a.get('sempre_ultima')), _int(a.get('ordem'), 10**6)))

    urls, salvos = _salvar_imagens(imagens)
    try:
        with transaction.atomic():
            disciplina = Disciplina.objects.create(
                nome=nome,
                descricao=str(dados.get('descricao') or ''),
                professor=professor,
                area=area,
            )
            resumo = {'aulas': 0, 'imagens': len(urls), 'recursos': 0}
            for posicao, a in enumerate(aulas, start=1):
                aula = Aula.objects.create(
                    disciplina=disciplina,
                    titulo=(str(a.get('titulo') or '').strip() or f"Aula {posicao}")[:200],
                    ordem=posicao,
                    publicado=bool(a.get('publicado', False)),
                    sempre_ultima=bool(a.get('sempre_ultima', False)),
                    conteudo=_restaurar_imagens(str(a.get('conteudo') or ''), urls),
                )
                resumo['aulas'] += 1
                # Recursos: pacote atual (listas de dicts) e pacote antigo (listas de URLs)
                for modelo, chave, campo_url, antigo in ((Video, 'videos', 'url', 'recursos_videos'),
                                                         (PDF, 'pdfs', 'link', 'recursos_pdfs'),
                                                         (LinkUtil, 'links', 'url', None)):
                    itens = a.get(chave) or (a.get(antigo) if antigo else None) or []
                    for item in itens if isinstance(itens, list) else []:
                        url = item.get('url') if isinstance(item, dict) else item
                        if not isinstance(url, str) or not url.startswith(('http://', 'https://')) or len(url) > 200:
                            continue
                        titulo = (item.get('titulo') if isinstance(item, dict) else '') or url
                        modelo.objects.create(aula=aula, titulo=str(titulo)[:200], **{campo_url: url})
                        resumo['recursos'] += 1
    except Exception:
        for caminho in salvos:          # nada fica pela metade: remove as imagens já gravadas
            default_storage.delete(caminho)
        raise
    return disciplina, resumo
