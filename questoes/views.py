# Path: questoes/views.py
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from django.http import Http404
from academico.home import questionarios_disponiveis_para
from academico.permissoes import aula_do_professor, eh_dono_ou_staff, exigir_acesso_a_aula
from django.utils.http import url_has_allowed_host_and_scheme
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from .models import (
    Questao, Questionario, Alternativa, TentativaQuestionario, 
    RespostaQuestao, QuestaoQuestionario, QuizCapitulo, 
    TentativaQuiz, RespostaQuestaoQuiz, ExcecaoAlunoQuestionario,
    InfracaoQuestionario, DESCONTO_POR_INFRACAO,
)
from decimal import ROUND_HALF_UP
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from .forms import QuestaoForm, AlternativaFormSet, MINIMO_ALTERNATIVAS, rotulos_de_capitulos, CorrecaoDissertativaForm
from .models import MAXIMO_ALTERNATIVAS
from django.core.exceptions import ValidationError
from django.db import transaction
from django.core.files.base import ContentFile
from django.utils.text import slugify
from academico.models import Aluno, Aula, Disciplina
from decimal import Decimal, InvalidOperation
from django.utils import timezone

import datetime
import random
import csv
import re
from django.http import HttpResponse
from io import TextIOWrapper
from django.db.models import Count, Q

from urllib.parse import urlencode #Para voltar ao último filtro

def eh_professor(user):
    # Banco de questões, questionários e correções são do professor (a administração não acessa)
    return user.is_authenticated and getattr(user, 'tipo_usuario', None) == 'PROFESSOR'


# ==========================================
# SEÇÃO 1: GERENCIAMENTO DE QUESTÕES (PROFESSOR)
# ==========================================

# 1.1 Listar questões
@login_required
@user_passes_test(eh_professor)
def listar_questoes(request):
    from academico.models import Aula
    disciplinas = Disciplina.objects.filter(professor=request.user).order_by('nome')

    param_disciplina = request.GET.get('disciplina', '').strip()
    param_aula = request.GET.get('aula', '').strip()          # pk do capítulo, "sem" ou vazio
    param_tema = request.GET.get('tema', '').strip()
    param_subtema = request.GET.get('subtema', '').strip()
    param_tipo = request.GET.get('tipo', '').strip()
    param_codigo = request.GET.get('codigo', '').strip()[:20]   # identificador, ex.: ICE26-A1B2
    if not param_disciplina.isdigit():
        param_disciplina = ''
    if param_aula != 'sem' and not param_aula.isdigit():
        param_aula = ''

    questoes = (Questao.objects.filter(criador=request.user)
                .select_related('disciplina', 'aula', 'variacao_de')
                .prefetch_related('alternativas')
                .order_by('-data_criacao'))

    if param_disciplina:
        questoes = questoes.filter(disciplina_id=param_disciplina)
    if param_aula == 'sem':
        questoes = questoes.filter(aula__isnull=True)
    elif param_aula:
        questoes = questoes.filter(aula_id=param_aula)
    if param_tema:
        questoes = questoes.filter(tema__icontains=param_tema)
    if param_subtema:
        questoes = questoes.filter(subtema__icontains=param_subtema)
    if param_tipo:
        questoes = questoes.filter(tipo=param_tipo)
    if param_codigo:
        questoes = questoes.filter(identificador__icontains=param_codigo)

    # Capítulos de todas as disciplinas do professor, numerados como no site
    aulas = list(Aula.objects.filter(disciplina__in=disciplinas).order_by('disciplina__nome', 'disciplina_id', 'ordem'))
    rotulos = rotulos_de_capitulos(aulas)
    capitulos = [{'pk': a.pk, 'disciplina_id': a.disciplina_id, 'rotulo': rotulos[a.pk]} for a in aulas]

    questoes = list(questoes)
    for q in questoes:
        q.capitulo_rotulo = rotulos.get(q.aula_id) if q.aula_id else None

    # "Nova questão" já ligada ao capítulo filtrado; e voltar à lista filtrada depois de salvar
    aula_filtrada = next((a for a in aulas if str(a.pk) == param_aula), None)
    url_atual = request.get_full_path()

    return render(request, 'questoes/listar_questoes.html', {
        'questoes': questoes,
        'total': len(questoes),
        'disciplinas': disciplinas,
        'capitulos': capitulos,
        'aula_filtrada': aula_filtrada,
        'url_atual': url_atual,
        'param_disciplina': param_disciplina,
        'param_aula': param_aula,
        'param_tema': param_tema,
        'param_subtema': param_subtema,
        'param_tipo': param_tipo,
        'param_codigo': param_codigo,
        'filtrando': any([param_disciplina, param_aula, param_tema, param_subtema, param_tipo, param_codigo]),
    })

# 1.2 Criar questões
def _aula_de_origem(request):
    """Aula de onde o professor veio (?aula=<uuid> ou campo oculto no POST), se for dele."""
    valor = (request.POST.get('origem_aula') or request.GET.get('aula') or '').strip()
    if not valor:
        return None
    from academico.models import Aula
    try:
        return Aula.objects.select_related('disciplina').filter(
            uuid=valor, disciplina__professor=request.user).first()
    except (ValueError, ValidationError):
        return None


def _voltar_para_lista(request):
    """URL de retorno (?next= ou campo oculto) se for desta mesma aplicação; senão a lista."""
    destino = request.POST.get('next') or request.GET.get('next') or ''
    if destino and url_has_allowed_host_and_scheme(destino, allowed_hosts={request.get_host()},
                                                   require_https=request.is_secure()):
        return destino
    return reverse('listar_questoes')


def _formset_alternativas(request, instance, tipo):
    """Formset de alternativas já sabendo o tipo da questão (para validar o mínimo)."""
    if request.method == 'POST':
        formset = AlternativaFormSet(request.POST, request.FILES, instance=instance)
    else:
        formset = AlternativaFormSet(instance=instance)
    formset.tipo = tipo
    return formset


@login_required
@user_passes_test(eh_professor)
def criar_questao(request):
    aula_origem = _aula_de_origem(request)

    if request.method == 'POST':
        form = QuestaoForm(request.POST, request.FILES, user=request.user)
        formset = _formset_alternativas(request, Questao(), request.POST.get('tipo'))
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                questao = form.save(commit=False)
                questao.criador = request.user
                questao.save()
                formset.instance = questao
                formset.save()
            messages.success(request, f"Questão {questao.identificador} criada com sucesso!")
            if aula_origem:
                return redirect('visualizar_aula', aula_origem.uuid)
            return redirect(_voltar_para_lista(request))
    else:
        inicial = {}
        if aula_origem:
            inicial = {'disciplina': aula_origem.disciplina_id, 'aula': aula_origem.pk, 'tema': aula_origem.titulo}
        form = QuestaoForm(user=request.user, initial=inicial)
        formset = _formset_alternativas(request, Questao(), None)

    return render(request, 'questoes/form_questao.html', {
        'form': form, 'formset': formset, 'aula_origem': aula_origem,
        'minimo_alternativas': MINIMO_ALTERNATIVAS, 'maximo_alternativas': MAXIMO_ALTERNATIVAS, 'voltar': _voltar_para_lista(request),
    })

# 1.3 Editar questões
@login_required
@user_passes_test(eh_professor)
def editar_questao(request, pk):
    questao = get_object_or_404(Questao, pk=pk, criador=request.user)
    aula_origem = _aula_de_origem(request)

    if request.method == 'POST':
        form = QuestaoForm(request.POST, request.FILES, instance=questao, user=request.user)
        formset = _formset_alternativas(request, questao, request.POST.get('tipo'))
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                form.save()
                formset.save()
            messages.success(request, "Questão atualizada com sucesso!")
            if aula_origem:
                return redirect('visualizar_aula', aula_origem.uuid)
            return redirect(_voltar_para_lista(request))
    else:
        form = QuestaoForm(instance=questao, user=request.user)
        formset = _formset_alternativas(request, questao, questao.tipo)

    return render(request, 'questoes/form_questao.html', {
        'form': form, 'formset': formset, 'questao': questao, 'aula_origem': aula_origem,
        'minimo_alternativas': MINIMO_ALTERNATIVAS, 'maximo_alternativas': MAXIMO_ALTERNATIVAS, 'voltar': _voltar_para_lista(request),
    })

# 1.3b Gerar variação (cópia independente para ajustar)
def copiar_questao(original, criador):
    """Cria uma questão nova com os mesmos dados e cópias das alternativas.

    A original não é alterada. A cópia recebe identificador próprio e aponta para a
    original em `variacao_de`. Os arquivos de imagem são reaproveitados (mesmo arquivo).
    """
    with transaction.atomic():
        nova = Questao.objects.create(
            disciplina=original.disciplina, aula=original.aula, tema=original.tema,
            subtema=original.subtema, tipo=original.tipo, banca=original.banca,
            autoral=original.autoral, enunciado=original.enunciado, imagem=original.imagem,
            gabarito=original.gabarito, criador=criador, variacao_de=original,
        )
        Alternativa.objects.bulk_create([
            Alternativa(questao=nova, texto=alt.texto, imagem=alt.imagem, correta=alt.correta)
            for alt in original.alternativas.order_by('pk')
        ])
    return nova


@login_required
@user_passes_test(eh_professor)
def gerar_variacao_questao(request, pk):
    original = get_object_or_404(Questao, pk=pk, criador=request.user)
    if request.method != 'POST':
        return redirect('editar_questao', original.uuid)
    nova = copiar_questao(original, request.user)
    messages.success(request, f"Variação {nova.identificador} criada a partir de {original.identificador}. "
                              "Ajuste o que for diferente e salve.")
    destino = reverse('editar_questao', args=[nova.uuid])
    voltar = request.POST.get('next', '')
    if voltar and url_has_allowed_host_and_scheme(voltar, allowed_hosts={request.get_host()},
                                                  require_https=request.is_secure()):
        destino += '?' + urlencode({'next': voltar})
    return redirect(destino)

# 1.4 Excluir questões
@login_required
@user_passes_test(eh_professor)
def excluir_questao(request, pk):
    try:
        questao = Questao.objects.get(pk=pk, criador=request.user)
    except Questao.DoesNotExist:
        messages.warning(request, "Esta questão já foi excluída ou não existe.")
        return redirect('listar_questoes')
    
    # Captura a URL de origem, ignorando se for a própria página de exclusão ou confirmação
    referer = request.META.get('HTTP_REFERER')
    if referer and (reverse('excluir_questao', args=[questao.uuid]) in referer
                    or not url_has_allowed_host_and_scheme(referer, allowed_hosts={request.get_host()},
                                                          require_https=request.is_secure())):
        referer = None  # evita loop para a própria tela de exclusão e redirecionamento para site externo
    
    if request.method == 'POST':
        questao.delete()
        messages.success(request, "Questão excluída com sucesso!")
        
        # Se houver um referer válido (ex: a listagem filtrada), volta para lá
        if referer:
            return redirect(referer)
        return redirect('listar_questoes')
        
    return render(request, 'questoes/confirmar_exclusao_questao.html', {'questao': questao})

# 1.5 Exportar questões para CSV
@login_required
@user_passes_test(eh_professor)
def exportar_questoes_csv(request):
    questoes = Questao.objects.filter(criador=request.user).select_related('aula').prefetch_related('alternativas')
    
    response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
    response['Content-Disposition'] = 'attachment; filename="minhas_questoes.csv"'
    
    writer = csv.writer(response, delimiter=';')
    writer.writerow([
        'enunciado', 'tipo', 'banca', 'autoral', 'tema', 'subtema', 'gabarito', 'capitulo',
        'alt1', 'correta1', 'alt2', 'correta2', 'alt3', 'correta3', 'alt4', 'correta4', 'alt5', 'correta5'
    ])
    
    for q in questoes:
        alternativas = list(q.alternativas.all())
        row = [
            q.enunciado, q.tipo, q.banca or '', q.autoral, q.tema or '',
            q.subtema or '', q.gabarito or '', q.aula.titulo if q.aula else ''
        ]
        
        for i in range(MAXIMO_ALTERNATIVAS):
            if i < len(alternativas):
                row.append(alternativas[i].texto)
                row.append(str(alternativas[i].correta).lower())
            else:
                row.append('')
                row.append('')
        
        writer.writerow(row)
        
    return response

def _localizador_de_capitulos(disciplina):
    """Função que acha a aula da disciplina pelo título (sem diferenciar maiúsculas/espaços)
    ou pelo número do capítulo ("3", "Cap. 3", "Aula 03"; 0 ou "Apresentação" = primeira aula)."""
    import re
    from .caderno import normalizar
    aulas = list(disciplina.aulas.order_by('ordem'))
    por_titulo = {normalizar(a.titulo): a for a in aulas}

    def localizar(texto):
        chave = normalizar(texto)
        if not chave:
            return None
        if chave in por_titulo:
            return por_titulo[chave]
        if chave in ('apresentação', 'apresentacao') and aulas:
            return aulas[0]
        m = re.fullmatch(r'(?:cap(?:ítulo|itulo)?\.?|aula)?\s*(\d+)', chave)
        if m and int(m.group(1)) < len(aulas):
            return aulas[int(m.group(1))]
        return None
    return localizar


IMAGEM_CSV_TAMANHO_MAX = 5 * 1024 * 1024   # por imagem
IMAGEM_CSV_TEMPO_MAX = 15                   # segundos por imagem
IMAGEM_CSV_FORMATOS = {'PNG': 'png', 'JPEG': 'jpg', 'GIF': 'gif', 'WEBP': 'webp'}


def _imagem_do_csv(url, cache):
    """Baixa a imagem de um link público informado no CSV e devolve (nome, bytes).
    Levanta ValueError com o motivo. `cache` evita baixar o mesmo link duas vezes."""
    from io import BytesIO
    from pathlib import PurePosixPath
    from urllib.parse import urlparse
    from PIL import Image
    from academico.exportacao import baixar_url_publica

    if url in cache:
        return cache[url]
    conteudo = baixar_url_publica(url, IMAGEM_CSV_TAMANHO_MAX, IMAGEM_CSV_TEMPO_MAX)
    try:
        with Image.open(BytesIO(conteudo)) as img:
            formato = img.format
            img.verify()
    except Exception:
        raise ValueError("o link não leva a uma imagem válida")
    if formato not in IMAGEM_CSV_FORMATOS:
        raise ValueError(f"formato {formato} não aceito (use PNG, JPG, GIF ou WEBP)")
    base = slugify(PurePosixPath(urlparse(url).path).stem)[:60] or 'imagem'
    cache[url] = (f"{base}.{IMAGEM_CSV_FORMATOS[formato]}", conteudo)
    return cache[url]


# 1.6 Importar questões a partir de arquivo CSV
@login_required
@user_passes_test(eh_professor)
def importar_questoes_csv(request):
    if request.method == 'POST':
        csv_file = request.FILES.get('csv_file')
        disciplina_id = request.POST.get('disciplina_id')

        if not csv_file or not disciplina_id:
            messages.error(request, "Selecione uma disciplina e envie um arquivo CSV válido.")
            return redirect('listar_questoes')

        if not csv_file.name.endswith('.csv'):
            messages.error(request, "O arquivo enviado deve ter a extensão .csv.")
            return redirect('listar_questoes')

        disciplina = get_object_or_404(Disciplina, pk=disciplina_id, professor=request.user)

        try:
            raw_data = csv_file.read()
            file_content = None
            for encoding in ['utf-8-sig', 'utf-8', 'cp1252', 'latin-1', 'iso-8859-1']:
                try:
                    file_content = raw_data.decode(encoding)
                    break
                except UnicodeDecodeError:
                    continue

            if not file_content:
                messages.error(request, "Não foi possível ler a codificação do arquivo CSV.")
                return redirect('listar_questoes')

            from io import StringIO
            first_line = file_content.splitlines()[0] if file_content.splitlines() else ''
            delimiter = ';' if ';' in first_line else ','
            
            f = StringIO(file_content)
            reader = csv.DictReader(f, delimiter=delimiter)
            
            importadas = 0
            erros_linha = []
            sem_capitulo = []
            localizar_capitulo = _localizador_de_capitulos(disciplina)
            imagens_baixadas = {}

            def imagem(row, coluna):
                """(nome, bytes) da imagem do link na coluna, None se vazia; ValueError se falhar."""
                link = (row.get(coluna) or '').strip()
                if not link:
                    return None
                try:
                    return _imagem_do_csv(link, imagens_baixadas)
                except ValueError as e:
                    raise ValueError(f"imagem da coluna {coluna}: {e}")

            for index, row in enumerate(reader, start=2):
                try:
                    row = {k.lstrip('\ufeff').strip(): (v or '') for k, v in row.items() if k}

                    enunciado = row.get('enunciado')
                    if not enunciado or not str(enunciado).strip():
                        erros_linha.append(f"Linha {index}: Enunciado em branco.")
                        continue

                    tipo = (row.get('tipo') or 'MULTIPLA_ESCOLHA').upper().strip()
                    if tipo not in ('MULTIPLA_ESCOLHA', 'CERTO_ERRADO', 'DISSERTATIVA'):
                        tipo = 'MULTIPLA_ESCOLHA'
                    banca = row.get('banca', '').strip()
                    autoral = str(row.get('autoral', 'False')).strip().lower() in ['true', '1', 'sim', 's', 'yes']
                    tema = row.get('tema', '').strip()
                    subtema = row.get('subtema', '').strip()
                    gabarito = row.get('gabarito', '').strip()

                    # Capítulo: coluna "capitulo" (título da aula ou número) ou, sem ela, o tema
                    texto_capitulo = row.get('capitulo', '').strip()
                    aula = localizar_capitulo(texto_capitulo) or localizar_capitulo(tema)
                    if texto_capitulo and not aula:
                        sem_capitulo.append(index)

                    excedentes = [k for k, v in row.items()
                                  if re.fullmatch(r'(alt|imagem)(\d+)', k) and v.strip()
                                  and int(re.sub(r'\D', '', k)) > MAXIMO_ALTERNATIVAS]
                    if excedentes:
                        erros_linha.append(f"Linha {index}: no máximo {MAXIMO_ALTERNATIVAS} alternativas "
                                           f"(coluna {sorted(excedentes, key=lambda k: int(re.sub(r'[^0-9]', '', k)))[0]} preenchida).")
                        continue

                    # Alternativa = texto e/ou imagem (coluna imagemN com o link da imagem)
                    alternativas = []
                    for i in range(1, MAXIMO_ALTERNATIVAS + 1):
                        alt_texto = (row.get(f'alt{i}') or '').strip()
                        tem_imagem = bool((row.get(f'imagem{i}') or '').strip())
                        if alt_texto or tem_imagem:
                            correta = str(row.get(f'correta{i}', '')).strip().lower() in ['1', 'true', 'sim', 's', 'yes']
                            alternativas.append((i, alt_texto, correta))

                    # Mesmas regras do formulário para questões objetivas
                    if tipo != 'DISSERTATIVA':
                        minimo = MINIMO_ALTERNATIVAS.get(tipo, 2)
                        corretas = sum(1 for _, _, c in alternativas if c)
                        if len(alternativas) < minimo:
                            erros_linha.append(f"Linha {index}: precisa de pelo menos {minimo} alternativas.")
                            continue
                        if corretas != 1:
                            erros_linha.append(f"Linha {index}: marque exatamente uma alternativa correta (encontradas: {corretas}).")
                            continue

                    # Baixa as imagens antes de gravar: se alguma falhar, a linha inteira é ignorada
                    try:
                        imagem_enunciado = imagem(row, 'imagem')
                        imagens_alt = {i: imagem(row, f'imagem{i}') for i, _, _ in alternativas}
                    except ValueError as e:
                        erros_linha.append(f"Linha {index}: {e}.")
                        continue

                    with transaction.atomic():
                        questao = Questao.objects.create(
                            disciplina=disciplina, aula=aula, tipo=tipo,
                            enunciado=enunciado.strip(),
                            banca=None if autoral or not banca else banca,
                            autoral=autoral or not banca,   # sem banca informada, conta como autoral
                            tema=tema or (aula.titulo if aula else None),
                            subtema=subtema or None,
                            gabarito=gabarito or None,
                            criador=request.user,
                        )
                        if imagem_enunciado:
                            questao.imagem.save(imagem_enunciado[0], ContentFile(imagem_enunciado[1]))
                        for i, texto, correta in alternativas:
                            alt = Alternativa(questao=questao, texto=texto or None, correta=correta)
                            if imagens_alt.get(i):
                                alt.imagem.save(imagens_alt[i][0], ContentFile(imagens_alt[i][1]), save=False)
                            alt.save()
                    importadas += 1
                except Exception as ex:
                    erros_linha.append(f"Linha {index}: Erro ({str(ex)})")

            if sem_capitulo:
                linhas = ", ".join(str(n) for n in sem_capitulo[:8]) + ("…" if len(sem_capitulo) > 8 else "")
                messages.warning(request, f"{len(sem_capitulo)} questão(ões) importada(s) sem capítulo: o capítulo "
                                          f"informado não existe em {disciplina.nome} (linhas {linhas}).")

            if importadas > 0:
                messages.success(request, f"Importação concluída com sucesso! {importadas} questão(ões) cadastrada(s).")
            
            if erros_linha:
                detalhes_erros = " | ".join(erros_linha[:3])
                messages.warning(request, f"Atenção: {len(erros_linha)} linha(s) ignorada(s). {detalhes_erros}")
            elif importadas == 0:
                messages.error(request, "Nenhuma questão foi importada. Verifique se as colunas correspondem ao modelo.")
                
        except Exception as e:
            messages.error(request, f"Erro crítico ao processar o arquivo CSV: {e}")

    return redirect('listar_questoes')

# 1.7 Dashboard de questões
@login_required
@user_passes_test(eh_professor)
def dashboard_questoes(request):
    disciplinas = Disciplina.objects.filter(professor=request.user)
    disciplina_id = request.GET.get('disciplina')
    
    questoes = Questao.objects.filter(criador=request.user)
    
    if disciplina_id:
        questoes = questoes.filter(disciplina_id=disciplina_id)

    total_questoes = questoes.count()
    total_autoriais = questoes.filter(autoral=True).count()
    total_bancas = questoes.exclude(banca__isnull=True).exclude(banca="").count()

    por_disciplina = questoes.values('disciplina__nome').annotate(total=Count('id')).order_by('-total')
    por_banca = questoes.exclude(banca__isnull=True).exclude(banca="").values('banca').annotate(total=Count('id')).order_by('-total')
    
    por_tema = []
    por_subtema = []
    if disciplina_id:
        por_tema = questoes.exclude(tema__isnull=True).exclude(tema="").values('tema').annotate(total=Count('id')).order_by('-total')
        por_subtema = questoes.exclude(subtema__isnull=True).exclude(subtema="").values('subtema').annotate(total=Count('id')).order_by('-total')

    return render(request, 'questoes/dashboard_questoes.html', {
        'total_questoes': total_questoes,
        'total_autoriais': total_autoriais,
        'total_bancas': total_bancas,
        'por_disciplina': por_disciplina,
        'por_tema': por_tema,
        'por_subtema': por_subtema,
        'por_banca': por_banca,
        'disciplinas': disciplinas,
        'disciplina_id': disciplina_id,
    })


# ==========================================
# SEÇÃO 2: GERENCIAMENTO DE QUESTIONÁRIOS (PROFESSOR)
# ==========================================

# 2.1 Criar questionário
@login_required
@user_passes_test(eh_professor)
def criar_questionario(request):
    """Monta um questionário com questões de uma ou de várias disciplinas.

    Todas as questões do professor vão para a página de uma vez; disciplina, capítulo,
    tipo, tema, subtema e código são filtrados ali mesmo (sem recarregar), para que a
    seleção feita à direita nunca se perca ao trocar de filtro."""
    disciplinas = list(Disciplina.objects.filter(professor=request.user).order_by('nome'))

    if request.method == 'POST':
        titulo = (request.POST.get('titulo') or '').strip()
        ids = [i for i in request.POST.getlist('questoes_selecionadas') if i.isdigit()]
        ids = list(dict.fromkeys(ids))   # sem repetição, na ordem escolhida

        if not titulo:
            messages.error(request, "Informe o título do questionário.")
            return redirect('criar_questionario')
        validas = {q.pk: q for q in Questao.objects.filter(pk__in=ids, criador=request.user)}
        ids = [int(i) for i in ids if int(i) in validas]
        if not ids:
            messages.error(request, "Você deve selecionar ao menos uma questão para o questionário.")
            return redirect('criar_questionario')

        # Disciplina do questionário: a das questões, se forem todas da mesma; senão fica vazia ("Várias disciplinas")
        das_questoes = {validas[i].disciplina_id for i in ids}
        disciplina_id = das_questoes.pop() if len(das_questoes) == 1 else None

        with transaction.atomic():
            questionario = Questionario.objects.create(titulo=titulo, disciplina_id=disciplina_id, criador=request.user)
            for q_id in ids:
                try:
                    nota = Decimal((request.POST.get(f'nota_questao_{q_id}') or '1').replace(',', '.'))
                    if not nota.is_finite() or nota <= 0 or nota >= 1000:
                        nota = Decimal('1')
                except InvalidOperation:
                    nota = Decimal('1')
                QuestaoQuestionario.objects.create(questionario=questionario, questao_id=q_id, nota=nota)

        messages.success(request, "Questionário criado com sucesso!")
        return redirect('listar_questionarios')

    questoes = (Questao.objects.filter(criador=request.user, disciplina__in=disciplinas)
                .select_related('disciplina', 'aula')
                .prefetch_related('alternativas')
                .order_by('disciplina__nome', 'aula__ordem', 'identificador'))
    aulas = Aula.objects.filter(disciplina__in=disciplinas).order_by('disciplina_id', 'ordem', 'pk')
    rotulos = rotulos_de_capitulos(aulas)
    capitulos = [{'pk': a.pk, 'disciplina_id': a.disciplina_id, 'rotulo': rotulos[a.pk]} for a in aulas]

    # Disciplina inicial: ?disciplina=<id> (atalhos de outras páginas) ou a única do professor
    param = request.GET.get('disciplina', '')
    inicial = param if any(str(d.pk) == param for d in disciplinas) else (
        str(disciplinas[0].pk) if len(disciplinas) == 1 else '')

    return render(request, 'questoes/criar_questionario.html', {
        'disciplinas': disciplinas,
        'questoes': questoes,
        'capitulos': capitulos,
        'disciplina_inicial': inicial,
    })

# 2.2 Listagem de questionários
@login_required
@user_passes_test(eh_professor)
def listar_questionarios(request):
    from django.db.models import Prefetch, Q
    disciplinas = Disciplina.objects.filter(professor=request.user).order_by('nome')
    questionarios = (Questionario.objects.filter(criador=request.user).select_related('disciplina', 'aplicacao_de')
                     .prefetch_related('turmas', Prefetch('questoes', queryset=Questao.objects.select_related('disciplina')))
                     .order_by('disciplina__nome', '-data_criacao'))

    disciplina_id = request.GET.get('disciplina', '')
    if disciplina_id.isdigit():
        # inclui os questionários de várias disciplinas que têm questões desta
        questionarios = questionarios.filter(Q(disciplina_id=disciplina_id) | Q(questoes__disciplina_id=disciplina_id)).distinct()

    agora = timezone.now()
    questionarios = list(questionarios)
    # Aplicação em sala aberta agora (para o botão "Painel da aula" no cartão do questionário de origem)
    salas_abertas = {}
    for apl in (Questionario.objects.filter(criador=request.user, aplicacao_de__in=questionarios)
                .filter(Q(data_fim__isnull=True) | Q(data_fim__gte=agora)).order_by('data_criacao')):
        salas_abertas[apl.aplicacao_de_id] = apl          # a mais recente fica
    for q in questionarios:
        q.lista_questoes = list(q.questoes.all())
        q.sala_aberta = salas_abertas.get(q.pk)
        q.disciplinas_das_questoes = sorted({x.disciplina.nome for x in q.lista_questoes})
        q.status, q.status_texto, q.progresso = _status_do_prazo(q, agora)

    return render(request, 'questoes/listar_questionarios.html', {
        'questionarios': questionarios,
        'disciplinas': disciplinas,
        'param_disciplina': disciplina_id,
    })

def _status_do_prazo(q, agora):
    """Cor do cartão na lista: 'verde' (no prazo, 1ª metade), 'amarelo' (da metade em diante),
    'vermelho' (encerrado) ou 'neutro' (ainda não abriu / sem prazo). Retorna (cor, texto, % decorrido)."""
    from django.utils.timesince import timeuntil
    if q.data_fim and agora > q.data_fim:
        return 'vermelho', 'Encerrado', 100
    if q.data_inicio and agora < q.data_inicio:
        return 'neutro', f"Abre em {timeuntil(q.data_inicio, agora).split(',')[0]}", 0
    if not q.data_fim:
        return ('verde', 'Aberto (sem data de fechamento)', 0) if q.data_inicio else ('neutro', 'Prazo não configurado', 0)
    inicio = q.data_inicio or q.data_criacao
    total = (q.data_fim - inicio).total_seconds()
    decorrido = (agora - inicio).total_seconds()
    progresso = int(max(0, min(100, decorrido / total * 100))) if total > 0 else 100
    resta = f"fecha em {timeuntil(q.data_fim, agora).split(',')[0]}"
    if progresso >= 50:
        return 'amarelo', f"Mais da metade do prazo · {resta}", progresso
    return 'verde', f"No prazo · {resta}", progresso


# 2.3 Detalhes do questionário
@login_required
@user_passes_test(eh_professor)
def detalhe_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)

    from django.db.models import Q
    from academico.models import Turma
    # Turmas do professor ligadas à disciplina do questionário (ou às disciplinas das questões, se forem várias)
    if questionario.disciplina_id:
        disciplinas_ids = [questionario.disciplina_id]
    else:
        disciplinas_ids = list(questionario.questoes.values_list('disciplina_id', flat=True))
    turmas = Turma.objects.filter(
        Q(professor=request.user, disciplinas__in=disciplinas_ids)
        | Q(pk__in=list(questionario.turmas.values_list('pk', flat=True)))   # as já atribuídas continuam visíveis
    ).distinct().order_by('-ano', 'nome')

    # Alunos de todas essas turmas: a página mostra só os das turmas marcadas (sem precisar salvar antes)
    alunos = (Aluno.objects.filter(turmas__in=turmas).distinct().select_related('user')
              .prefetch_related('turmas').order_by('user__first_name', 'user__last_name', 'user__username'))
    ids_turmas = {t.pk for t in turmas}
    for aluno in alunos:
        aluno.turmas_ids = " ".join(str(t.pk) for t in aluno.turmas.all() if t.pk in ids_turmas)

    if request.method == 'POST':
        erros = []
        data_inicio = _ler_data_hora(request.POST.get('data_inicio'))
        data_fim = _ler_data_hora(request.POST.get('data_fim'))
        if data_inicio and data_fim and data_fim <= data_inicio:
            erros.append("A data/hora de término deve ser depois da de início.")
        # Sem "Abre em", o questionário abre na hora para as turmas marcadas (e para o link):
        # só com a confirmação explícita "Abrir agora", para não liberar uma prova sem querer.
        vai_para_alunos = (any(t.isdigit() and int(t) in ids_turmas for t in request.POST.getlist('turmas_selecionadas'))
                           or request.POST.get('acesso_link') == 'on')
        if vai_para_alunos and not data_inicio and request.POST.get('abrir_agora') != 'on':
            erros.append('Defina a data e a hora em "Abre em" ou marque "Abrir agora": sem data de abertura, '
                         'o questionário fica disponível aos alunos assim que for salvo. Nada foi alterado.')
        duracao_txt = (request.POST.get('duracao_minutos') or '').strip()
        duracao = None
        if duracao_txt:
            if not duracao_txt.isdigit() or not 1 <= int(duracao_txt) <= 1440:
                erros.append("A duração deve ser um número inteiro de minutos entre 1 e 1440 (24 h).")
            else:
                duracao = int(duracao_txt)
        if erros:
            for e in erros:
                messages.error(request, e)
            return redirect('detalhe_questionario', pk=questionario.pk)

        # Valores das questões: só enquanto o questionário não abriu (avaliado antes de mudar as datas)
        pode_alterar_valores = questionario.pode_alterar_questoes

        questionario.data_inicio = data_inicio
        questionario.data_fim = data_fim
        questionario.duracao_minutos = duracao
        questionario.liberar_revisao = request.POST.get('liberar_revisao') == 'on'
        questionario.acesso_link = request.POST.get('acesso_link') == 'on'
        if questionario.acesso_link and not questionario.token_link:
            questionario.gerar_token_link()
        questionario.save()

        # Só turmas que a página ofereceu (as do professor ligadas às disciplinas)
        turmas_ids = [t for t in request.POST.getlist('turmas_selecionadas') if t.isdigit() and int(t) in ids_turmas]
        questionario.turmas.set(turmas_ids)

        # Público-alvo: toda a turma ou só alunos escolhidos (entre os das turmas marcadas)
        questionario.excecoes_alunos.all().delete()
        if request.POST.get('modo_aplicacao') == 'aluno':
            escolhidos = Aluno.objects.filter(
                pk__in=[a for a in request.POST.getlist('alunos_selecionados') if a.isdigit()],
                turmas__in=turmas_ids,
            ).distinct()
            ExcecaoAlunoQuestionario.objects.bulk_create(
                [ExcecaoAlunoQuestionario(questionario=questionario, aluno=a) for a in escolhidos])
            if not escolhidos:
                messages.warning(request, "Nenhum aluno foi marcado: o questionário ficou disponível para todas as turmas selecionadas.")

        for qq in (questionario.itens.all() if pode_alterar_valores else []):
            nota_str = request.POST.get(f'nota_questao_{qq.questao.id}')
            if nota_str is not None:
                try:
                    nota = Decimal(nota_str.replace(',', '.'))
                    if nota.is_finite() and 0 < nota < 1000:
                        qq.nota = nota
                        qq.save()
                except InvalidOperation:
                    pass

        if pode_alterar_valores:
            messages.success(request, "Configurações e notas das questões salvas com sucesso!")
        else:
            messages.success(request, "Configurações salvas. Os valores das questões não foram alterados porque o questionário já foi aberto.")
        return redirect('detalhe_questionario', pk=questionario.pk)

    excecoes_atuais = set(questionario.excecoes_alunos.values_list('aluno_id', flat=True))
    status, status_texto, progresso = _status_do_prazo(questionario, timezone.now())
    turmas_marcadas = set(questionario.turmas.values_list('pk', flat=True))
    # Vindo de "Clonar" com "manter as mesmas turmas": só pré-marca; vale quando o professor salvar
    turmas_sugeridas = False
    if not turmas_marcadas and request.GET.get('turmas'):
        sugeridas = {int(t) for t in request.GET['turmas'].split(',') if t.isdigit()} & ids_turmas
        if sugeridas:
            turmas_marcadas, turmas_sugeridas = sugeridas, True
    return render(request, 'questoes/detalhe_questionario.html', {
        'questionario': questionario,
        'status': status, 'status_texto': status_texto, 'progresso': progresso,
        'turmas': turmas,
        'turmas_marcadas': turmas_marcadas,
        'motivo_bloqueio': questionario.motivo_bloqueio_questoes(),
        'turmas_sugeridas': turmas_sugeridas,
        'alunos': alunos,
        'excecoes_atuais': excecoes_atuais,
        'modo_atual': 'aluno' if excecoes_atuais else 'turma',
        # Já está aberto sem data de abertura (turmas ou link): a opção vem marcada para não travar o salvar
        'abrir_agora_marcado': not questionario.data_inicio and (bool(turmas_marcadas) and not turmas_sugeridas
                                                                 or questionario.acesso_link),
    })


def _ler_data_hora(texto):
    """Converte o valor de um <input type="datetime-local"> em data/hora com fuso (ou None)."""
    from django.utils.dateparse import parse_datetime
    valor = parse_datetime((texto or '').strip()) if texto else None
    if valor and timezone.is_naive(valor):
        valor = timezone.make_aware(valor)
    return valor

# 2.4 Excluir questionário
@login_required
@user_passes_test(eh_professor)
def excluir_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    if request.method == 'POST':
        # Exclusão protegida: exige a senha do próprio usuário
        if not request.user.check_password(request.POST.get('senha') or ''):
            messages.error(request, f"Senha incorreta: o questionário \"{questionario.titulo}\" não foi excluído.")
            return redirect('listar_questionarios')
        titulo = questionario.titulo
        questionario.delete()
        messages.success(request, f"Questionário \"{titulo}\" excluído com sucesso!")
        return redirect('listar_questionarios')
    # A exclusão é feita pelo formulário (POST) da lista; o template de confirmação nunca existiu
    return redirect('listar_questionarios')

# 2.5 Gerenciar questionários
@login_required
@user_passes_test(eh_professor)
def gerenciar_questionarios(request):
    questionarios = (Questionario.objects.filter(criador=request.user).select_related('disciplina', 'aplicacao_de')
                     .order_by('disciplina__nome', '-data_criacao'))
    
    disciplina_id = request.GET.get('disciplina')
    if disciplina_id:
        questionarios = questionarios.filter(disciplina_id=disciplina_id)

    disciplinas = Disciplina.objects.all()

    return render(request, 'questoes/gerenciar_questionarios.html', {
        'questionarios': questionarios,
        'disciplinas': disciplinas,
        'param_disciplina': disciplina_id,
    })

# 2.6 Fechar/Cancelar questionário
@login_required
@user_passes_test(eh_professor)
def fechar_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    if request.method == 'POST':
        questionario.data_fim = timezone.now()
        questionario.save()
        messages.success(request, f"O questionário '{questionario.titulo}' foi encerrado com sucesso.")
    return redirect('listar_questionarios')

@login_required
@user_passes_test(eh_professor)
@require_POST
def alternar_revisao_questionario(request, pk):
    """Libera (ou volta a bloquear) a revisão detalhada e o gabarito direto da listagem.
    Mesmo efeito da caixa "Liberar revisão detalhada e gabarito" em Configurar."""
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    questionario.liberar_revisao = request.POST.get('liberar') == '1'
    questionario.save(update_fields=['liberar_revisao'])
    if questionario.liberar_revisao:
        messages.success(request, f'Revisão e gabarito de "{questionario.titulo}" liberados: os alunos já podem ver '
                                  'a revisão detalhada após o envio.')
    else:
        messages.success(request, f'Revisão e gabarito de "{questionario.titulo}" bloqueados novamente.')
    if request.POST.get('voltar') == 'sala' and questionario.aplicacao_de_id:
        return redirect('painel_sala', pk=questionario.pk)
    destino = reverse('listar_questionarios')
    disciplina = request.POST.get('disciplina', '')
    if disciplina.isdigit():
        destino += f'?disciplina={disciplina}'
    return redirect(f'{destino}#q-{questionario.uuid}')

# 2.7 Exibir notas do aluno no questionário
@login_required
@user_passes_test(eh_professor)
def notas_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    ordem = _ordem_notas(request.GET.get('ordem'))
    dados_turmas, resumo = _dados_notas(questionario, ordem)
    return render(request, 'questoes/notas_questionario.html', {
        'questionario': questionario,
        'visitantes': _dados_visitantes(questionario, ordem),
        'dados_turmas': dados_turmas,
        'resumo': resumo,
        'ordem': ordem,
        'publico_restrito': resumo['publico_restrito'],
    })


@login_required
@user_passes_test(eh_professor)
def exportar_notas_csv(request, pk):
    """CSV com os dados da página de notas (mesma lista e mesma ordem escolhida na página)."""
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    ordem = _ordem_notas(request.GET.get('ordem'))
    dados_turmas, resumo = _dados_notas(questionario, ordem)

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    nome = slugify(questionario.titulo)[:60] or 'questionario'
    response['Content-Disposition'] = f'attachment; filename="notas-{nome}.csv"'
    response.write('\ufeff')   # BOM: o Excel abre os acentos corretamente
    w = csv.writer(response, delimiter=';')
    w.writerow(['Turma', 'Aluno', 'Login', 'Status', 'Entregue em', 'Acessos', 'Infrações', 'Nota base', 'Desconto', 'Nota', 'Nota máxima'])
    dec = lambda v: f"{v:.2f}".replace('.', ',') if v is not None else ''
    nota_max = f"{questionario.nota_total:.2f}".replace('.', ',')
    for grupo in dados_turmas:
        for item in grupo['alunos']:
            t = item['tentativa']
            entregue = timezone.localtime(t.data_resposta).strftime('%d/%m/%Y %H:%M') if t and t.finalizado else ''
            nota = f"{item['nota']:.2f}".replace('.', ',') if item['nota'] is not None else ''
            fin = t is not None and t.finalizado
            w.writerow([grupo['turma'].nome, item['nome'], item['aluno'].user.username, item['status'],
                        entregue, item['tentativas_iniciadas'], item['infracoes'],
                        dec(t.nota_base) if fin else '', dec(t.desconto_infracoes) if fin else '', nota, nota_max])
    for item in _dados_visitantes(questionario, ordem):
        t = item['tentativa']
        fin = t.finalizado
        entregue = timezone.localtime(t.data_resposta).strftime('%d/%m/%Y %H:%M') if fin else ''
        nome = item['nome'] + (f" ({item['identificacao']})" if item['identificacao'] else '')
        w.writerow(['Pelo link (sem cadastro)', nome, '', item['status'], entregue, item['tentativas_iniciadas'],
                    item['infracoes'], dec(t.nota_base) if fin else '', dec(t.desconto_infracoes) if fin else '',
                    dec(item['nota']), nota_max])
    w.writerow([])
    w.writerow(['Responderam', resumo['responderam']])
    w.writerow(['Não responderam', resumo['nao_responderam']])
    w.writerow(['Total de alunos', resumo['total']])
    return response


# 2.7b Estatísticas do questionário (painel do professor) e exportação em PDF
@login_required
@user_passes_test(eh_professor)
def estatisticas_questionario(request, pk):
    from .estatisticas import calcular
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    return render(request, 'questoes/estatisticas_questionario.html', calcular(questionario))


@login_required
@user_passes_test(eh_professor)
def exportar_estatisticas_pdf(request, pk):
    from .estatisticas import calcular
    from .estatisticas_pdf import gerar_pdf
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    conteudo = gerar_pdf(calcular(questionario))
    response = HttpResponse(conteudo, content_type='application/pdf')
    nome = slugify(questionario.titulo)[:60] or 'questionario'
    response['Content-Disposition'] = f'attachment; filename="estatisticas-{nome}.pdf"'
    return response


# Ordenações aceitas na página de notas (o "-" inverte)
ORDENS_NOTAS = ('nome', '-nome', 'nota', '-nota', 'status', '-status')
# Ordem dos status: respondidos primeiro em "status"; pendentes primeiro em "-status"
PESO_STATUS = {'Respondido': 0, 'Em andamento': 1, 'Bloqueado': 2, 'Não respondido': 3}


def _ordem_notas(valor):
    return valor if valor in ORDENS_NOTAS else 'nome'


def _dados_notas(questionario, ordem):
    """Alunos por turma com status e nota. Se o questionário foi liberado só para alguns alunos
    (público-alvo específico), lista apenas esses. Retorna (dados_turmas, resumo)."""
    tentativas_por_aluno = {t.aluno_id: t for t in TentativaQuestionario.objects.filter(questionario=questionario, aluno__isnull=False)
                            .annotate(qtd_infracoes=Count('infracoes', distinct=True),
                                      dissertativas_pendentes=Count('respostas', distinct=True, filter=Q(
                                          respostas__questao__tipo='DISSERTATIVA', respostas__corrigida=False)))}
    escolhidos = set(questionario.excecoes_alunos.filter(ativo=True).values_list('aluno_id', flat=True))
    publico_restrito = questionario.excecoes_alunos.exists()

    dados_turmas, unicos = [], {}
    for turma in questionario.turmas.order_by('-ano', 'nome'):
        alunos = turma.alunos_na_turma.select_related('user')
        if publico_restrito:
            alunos = alunos.filter(pk__in=escolhidos)
        itens = []
        for aluno in alunos:
            tentativa = tentativas_por_aluno.get(aluno.user_id)
            if not tentativa:
                status = "Não respondido"
            elif tentativa.finalizado:
                status = "Respondido"
            elif tentativa.tentativas_iniciadas > 2:
                status = "Bloqueado"
            else:
                status = "Em andamento"
            item = {
                'aluno': aluno,
                'nome': aluno.user.get_full_name() or aluno.user.username,
                'tentativa': tentativa,
                'status': status,
                'tentativas_iniciadas': tentativa.tentativas_iniciadas if tentativa else 0,
                'nota': tentativa.nota_obtida if tentativa and tentativa.finalizado else None,
                'infracoes': tentativa.qtd_infracoes if tentativa else 0,
                'a_corrigir': tentativa.dissertativas_pendentes if tentativa and tentativa.finalizado else 0,
            }
            itens.append(item)
            unicos[aluno.pk] = status

        _ordenar_itens(itens, ordem)
        respondidos = sum(1 for i in itens if i['status'] == 'Respondido')
        dados_turmas.append({'turma': turma, 'alunos': itens,
                             'respondidos': respondidos, 'pendentes': len(itens) - respondidos})

    # Resumo no topo: cada aluno conta uma vez, mesmo que esteja em duas turmas
    responderam = sum(1 for st in unicos.values() if st == 'Respondido')
    resumo = {
        'total': len(unicos),
        'responderam': responderam,
        'nao_responderam': len(unicos) - responderam,
        'percentual': round(responderam / len(unicos) * 100) if unicos else 0,
        'publico_restrito': publico_restrito,
    }
    return dados_turmas, resumo


def _dados_visitantes(questionario, ordem):
    """Tentativas de quem respondeu pelo link (sem cadastro), no mesmo formato da lista de alunos."""
    tentativas = (TentativaQuestionario.objects.filter(questionario=questionario, aluno__isnull=True)
                  .annotate(qtd_infracoes=Count('infracoes', distinct=True),
                            dissertativas_pendentes=Count('respostas', distinct=True, filter=Q(
                                respostas__questao__tipo='DISSERTATIVA', respostas__corrigida=False))))
    itens = []
    for t in tentativas:
        if t.finalizado:
            status = "Respondido"
        elif t.tentativas_iniciadas > 2:
            status = "Bloqueado"
        else:
            status = "Em andamento"
        itens.append({
            'tentativa': t, 'nome': t.nome_respondente, 'identificacao': t.identificacao_visitante,
            'status': status, 'tentativas_iniciadas': t.tentativas_iniciadas,
            'nota': t.nota_obtida if t.finalizado else None, 'infracoes': t.qtd_infracoes,
            'a_corrigir': t.dissertativas_pendentes if t.finalizado else 0,
        })
    _ordenar_itens(itens, ordem)
    return itens


def _ordenar_itens(itens, ordem):
    from unicodedata import normalize
    chave_nome = lambda i: normalize('NFKD', i['nome'].casefold()).encode('ascii', 'ignore').decode()
    campo, inverso = ordem.lstrip('-'), ordem.startswith('-')
    itens.sort(key=chave_nome)                      # desempate sempre alfabético (A-Z)
    if campo == 'nome':
        itens.sort(key=chave_nome, reverse=inverso)
    elif campo == 'nota':
        # "nota" = maior primeiro; "-nota" = menor primeiro; quem não tem nota fica sempre no fim
        com = [i for i in itens if i['nota'] is not None]
        sem = [i for i in itens if i['nota'] is None]
        com.sort(key=lambda i: i['nota'], reverse=not inverso)
        itens[:] = com + sem
    elif campo == 'status':
        itens.sort(key=lambda i: PESO_STATUS[i['status']] if not inverso else -PESO_STATUS[i['status']])


# 2.7c Remover uma questão do questionário (só antes de abrir)
@login_required
@user_passes_test(eh_professor)
@require_POST
def remover_questao_questionario(request, pk, questao_pk):
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    item = get_object_or_404(QuestaoQuestionario.objects.select_related('questao'), questionario=questionario, questao_id=questao_pk)
    motivo = questionario.motivo_bloqueio_questoes()
    if motivo:
        messages.error(request, f"Não é possível remover questões: {motivo}. Se precisar de outra versão, use \"Clonar\".")
    elif questionario.itens.count() <= 1:
        messages.error(request, "O questionário precisa ter pelo menos uma questão.")
    else:
        item.delete()   # só tira do questionário; a questão continua no banco de questões
        messages.success(request, f"Questão [{item.questao.identificador}] removida do questionário. Ela continua no banco de questões.")
    return redirect(reverse('detalhe_questionario', args=[questionario.pk]) + '#questoes')


# 2.7b Clonar questionário (reutilizar em outra turma ou em outro momento)
@login_required
@user_passes_test(eh_professor)
@require_POST
def clonar_questionario(request, pk):
    """Cria uma cópia com as mesmas questões (e valores), disciplina e duração.
    Não copia: datas, turmas (no máximo vêm pré-marcadas), respostas, notas, infrações,
    alunos específicos e a liberação da revisão. Assim a cópia nunca aparece para alunos
    antes de o professor configurá-la e salvar."""
    original = get_object_or_404(Questionario, pk=pk, criador=request.user)
    titulo = (request.POST.get('titulo') or '').strip()[:200] or f"Cópia de {original.titulo}"[:200]

    with transaction.atomic():
        copia = Questionario.objects.create(
            titulo=titulo,
            disciplina=original.disciplina,
            criador=request.user,
            duracao_minutos=original.duracao_minutos,
            liberar_revisao=False,
        )
        QuestaoQuestionario.objects.bulk_create([
            QuestaoQuestionario(questionario=copia, questao_id=item.questao_id, nota=item.nota)
            for item in original.itens.order_by('id')
        ])

    # As turmas NÃO são gravadas aqui: sem datas, o questionário ficaria aberto aos alunos na hora.
    # Com "manter as mesmas turmas", elas chegam só pré-marcadas na configuração.
    destino = reverse('detalhe_questionario', args=[copia.pk])
    if request.POST.get('manter_turmas') == '1':
        ids = ",".join(str(pk) for pk in original.turmas.values_list('pk', flat=True))
        if ids:
            destino += f"?turmas={ids}"
    messages.success(request, f'Questionário clonado como "{copia.titulo}". Confira as turmas, defina as datas '
                              f'e clique em salvar: a cópia só fica disponível aos alunos depois disso.')
    return redirect(destino)


# 2.8 Liberar nova tentativa de resposta do questionário
@login_required
@user_passes_test(eh_professor)
@require_POST   # só pelo botão da tela de notas (com CSRF); um link aberto por engano não zera a prova
def liberar_tentativa_aluno(request, questionario_pk, aluno_user_id):
    questionario = get_object_or_404(Questionario, pk=questionario_pk, criador=request.user)
    
    tentativa = TentativaQuestionario.objects.filter(
        questionario=questionario, 
        aluno_id=aluno_user_id
    ).first()

    if tentativa:
        tentativa.tentativas_iniciadas = 0
        tentativa.finalizado = False
        tentativa.semente = None            # nova tentativa: nova ordem de questões/alternativas
        tentativa.inicio_tentativa = None   # e o cronômetro recomeça quando o aluno abrir
        tentativa.nota_base = None
        tentativa.desconto_infracoes = 0
        tentativa.finalizado_em = None
        tentativa.tempo_ativo_segundos = None
        tentativa.save()
        tentativa.infracoes.all().delete()  # infrações da tentativa anterior não pesam na nova
        messages.success(request, f"Tentativa liberada com sucesso para o aluno!")
    else:
        messages.warning(request, "Nenhuma tentativa encontrada para este aluno.")

    return redirect('notas_questionario', pk=questionario.pk)

# 2.9 Visualizar questionário completo (Gabarito / Professor)
@login_required
@user_passes_test(eh_professor)
def visualizar_questionario_completo(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    itens = questionario.itens.select_related('questao', 'questao__disciplina')

    return render(request, 'questoes/visualizar_questionario_completo.html', {
        'questionario': questionario,
        'itens': itens,
    })

# 2.10 Visualizar questionário versão aluno (Sem Gabarito)
@login_required
@user_passes_test(eh_professor)
def visualizar_questionario_aluno(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    itens = questionario.itens.select_related('questao', 'questao__disciplina')

    return render(request, 'questoes/visualizar_questionario_aluno.html', {
        'questionario': questionario,
        'itens': itens,
    })

# 2.11 Visualizar resposta individual do aluno
@login_required
@user_passes_test(eh_professor)
def visualizar_resposta_aluno(request, questionario_pk, aluno_user_id):
    questionario = get_object_or_404(Questionario, pk=questionario_pk, criador=request.user)
    tentativa = get_object_or_404(TentativaQuestionario, questionario=questionario, aluno_id=aluno_user_id, finalizado=True)
    contexto = _contexto_revisao(questionario, tentativa)
    contexto['visualizacao_professor'] = True
    return render(request, 'questoes/aluno_revisar_questionario.html', contexto)


@login_required
@user_passes_test(eh_professor)
def visualizar_resposta_visitante(request, questionario_pk, tentativa_uuid):
    """Prova de quem respondeu pelo link (sem cadastro), na mesma tela das provas dos alunos."""
    questionario = get_object_or_404(Questionario, pk=questionario_pk, criador=request.user)
    tentativa = get_object_or_404(TentativaQuestionario, questionario=questionario, uuid=tentativa_uuid,
                                  aluno__isnull=True, finalizado=True)
    contexto = _contexto_revisao(questionario, tentativa)
    contexto['visualizacao_professor'] = True
    return render(request, 'questoes/aluno_revisar_questionario.html', contexto)


def _contexto_revisao(questionario, tentativa):
    """Questões com a resposta do aluno, o gabarito, o valor e a correção (dissertativas)."""
    respostas = {r.questao_id: r for r in tentativa.respostas.all()}
    valores = {item.questao_id: item.nota for item in questionario.itens.all()}
    itens, pendentes = [], 0
    for q in questionario.questoes.prefetch_related('alternativas'):
        resposta = respostas.get(q.pk)
        if q.tipo == 'DISSERTATIVA' and not (resposta and resposta.corrigida):
            pendentes += 1
        itens.append({
            'questao': q,
            'resposta': resposta,
            'valor': valores.get(q.pk),
            'alternativa_correta': next((a for a in q.alternativas.all() if a.correta), None) if q.tipo != 'DISSERTATIVA' else None,
        })
    return {
        'questionario': questionario,
        'tentativa': tentativa,
        'questoes_com_respostas': itens,
        'dissertativas_pendentes': pendentes,
    }


# 2.11b Corrigir uma questão dissertativa de uma tentativa
@login_required
@user_passes_test(eh_professor)
def corrigir_dissertativa(request, questionario_pk, aluno_user_id, questao_pk):
    # Só o professor que criou o questionário corrige
    questionario = get_object_or_404(Questionario, pk=questionario_pk, criador=request.user)
    tentativa = get_object_or_404(TentativaQuestionario, questionario=questionario, aluno_id=aluno_user_id, finalizado=True)
    return _tela_correcao(request, questionario, tentativa, questao_pk)


@login_required
@user_passes_test(eh_professor)
def corrigir_dissertativa_visitante(request, questionario_pk, tentativa_uuid, questao_pk):
    questionario = get_object_or_404(Questionario, pk=questionario_pk, criador=request.user)
    tentativa = get_object_or_404(TentativaQuestionario, questionario=questionario, uuid=tentativa_uuid,
                                  aluno__isnull=True, finalizado=True)
    return _tela_correcao(request, questionario, tentativa, questao_pk)


def _urls_tentativa(questionario, tentativa):
    """(url da prova, função questao_uuid -> url de correção), para aluno ou respondente pelo link."""
    if tentativa.aluno_id is None:
        return (reverse('visualizar_resposta_visitante', args=[questionario.uuid, tentativa.uuid]),
                lambda q: reverse('corrigir_dissertativa_visitante', args=[questionario.uuid, tentativa.uuid, q]))
    return (reverse('visualizar_resposta_aluno', args=[questionario.uuid, tentativa.aluno.uuid]),
            lambda q: reverse('corrigir_dissertativa', args=[questionario.uuid, tentativa.aluno.uuid, q]))


def _tela_correcao(request, questionario, tentativa, questao_pk):
    item = get_object_or_404(QuestaoQuestionario.objects.select_related('questao'),
                             questionario=questionario, questao_id=questao_pk, questao__tipo='DISSERTATIVA')
    questao, valor = item.questao, Decimal(item.nota)
    resposta, _ = RespostaQuestao.objects.get_or_create(tentativa=tentativa, questao=questao)

    # Ordem das dissertativas (a mesma de "Ver prova") para navegar entre elas
    dissertativas = [q.pk for q in questionario.questoes.all() if q.tipo == 'DISSERTATIVA']
    corrigidas = set(tentativa.respostas.filter(questao_id__in=dissertativas, corrigida=True).values_list('questao_id', flat=True))
    url_prova, url_corrigir = _urls_tentativa(questionario, tentativa)

    if request.method == 'POST':
        form = CorrecaoDissertativaForm(request.POST, valor_maximo=valor)
        if form.is_valid():
            with transaction.atomic():
                resposta.nota_atribuida = form.cleaned_data['nota']
                resposta.comentario_professor = form.cleaned_data['comentario'].strip()
                resposta.corrigida = True
                resposta.corrigida_em = timezone.now()
                resposta.save()
                _, _, nota_final = _recalcular_nota(tentativa)
            messages.success(request, f"Correção salva. Nota da questão: {resposta.nota_atribuida:.2f} / {valor:.2f}. "
                                      f"Nova nota final da prova: {nota_final:.2f}.")
            if 'proxima' in request.POST:
                corrigidas.add(questao.pk)
                proxima = next((qid for qid in dissertativas if qid not in corrigidas), None)
                if proxima:
                    return redirect(url_corrigir(Questao.objects.get(pk=proxima).uuid))
                messages.info(request, "Todas as dissertativas desta prova estão corrigidas.")
            return redirect(f"{url_prova}#questao-{questao.uuid}")
    else:
        form = CorrecaoDissertativaForm(valor_maximo=valor, initial={
            'nota': resposta.nota_atribuida, 'comentario': resposta.comentario_professor})

    return render(request, 'questoes/corrigir_dissertativa.html', {
        'questionario': questionario,
        'tentativa': tentativa,
        'aluno': tentativa.aluno,
        'nome_respondente': tentativa.nome_respondente,
        'questao': questao,
        'valor': valor,
        'resposta': resposta,
        'form': form,
        'url_prova': url_prova,
        'posicao': dissertativas.index(questao.pk) + 1,
        'total_dissertativas': len(dissertativas),
        'corrigidas': len(corrigidas),
    })

# 2.11c Gerar um novo link público (o anterior deixa de funcionar)
@login_required
@user_passes_test(eh_professor)
@require_POST
def gerar_novo_link_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    questionario.gerar_token_link()
    questionario.save(update_fields=['token_link'])
    messages.success(request, "Novo link gerado. O link anterior deixou de funcionar; quem já respondeu continua nas notas.")
    return redirect(reverse('detalhe_questionario', args=[questionario.pk]) + '#acesso-link')


# 2.12 Configurar público-alvo / exceções do questionário
@login_required
@user_passes_test(eh_professor)
def configurar_publico_questionario(request, pk):
    """O público-alvo agora é configurado na própria página do questionário (seção "Público-alvo")."""
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    return redirect(reverse('detalhe_questionario', args=[questionario.pk]) + '#publico-alvo')


# ==========================================
# SEÇÃO 3: QUESTIONÁRIOS E AVALIAÇÕES (ALUNO)
# ==========================================

# 3.1 Validação de perfil de aluno
def eh_aluno(user):
    return user.is_authenticated and getattr(user, 'tipo_usuario', None) == 'ALUNO'

# 3.2 Listagem de questionários para os alunos
@login_required
@user_passes_test(eh_aluno)
def listar_questionarios_aluno(request):
    from academico.models import Turma, Aluno
    
    perfil_aluno = Aluno.objects.filter(user=request.user).first()
    # Mesma regra do acesso: turmas do aluno, respeitando a restrição a alunos específicos
    questionarios = (questionarios_disponiveis_para(perfil_aluno).select_related('disciplina')
                     .order_by('disciplina__nome', '-data_criacao')) if perfil_aluno else Questionario.objects.none()
    agora = timezone.now()

    tentativas = TentativaQuestionario.objects.filter(aluno=request.user, finalizado=True)
    tentativas_dict = {t.questionario_id: t for t in tentativas}

    for q in questionarios:
        q.tentativa_aluno = tentativas_dict.get(q.pk)
        q.situacao_atual = q.situacao(agora)
        q.status, q.status_texto, q.progresso = _status_do_prazo(q, agora)
        q.total_questoes = q.questoes.count()
        q.nota_maxima = q.nota_total

    return render(request, 'questoes/aluno_listar_questionarios.html', {
        'questionarios': questionarios,
    })

# 3.3 Responder questionário
@login_required
@user_passes_test(eh_aluno)
def responder_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk)
    # Só questionários atribuídos às turmas do aluno (respeitando as restrições por aluno)
    aluno_perfil = Aluno.objects.filter(user=request.user).first()
    if not aluno_perfil or not questionarios_disponiveis_para(aluno_perfil).filter(pk=questionario.pk).exists():
        raise Http404

    if TentativaQuestionario.objects.filter(questionario=questionario, aluno=request.user, finalizado=True).exists():
        messages.warning(request, "Você já finalizou este questionário.")
        return redirect('listar_questionarios_aluno')

    aberta = TentativaQuestionario.objects.filter(questionario=questionario, aluno=request.user, finalizado=False).first()

    def obter_tentativa(agora):
        tentativa, _ = TentativaQuestionario.objects.get_or_create(
            questionario=questionario, aluno=request.user, finalizado=False,
            defaults={'tentativas_iniciadas': 0, 'inicio_tentativa': agora, 'semente': _nova_semente()},
        )
        return tentativa

    return _fluxo_prova(request, questionario, aberta, obter_tentativa,
                        url_resultado=reverse('resultado_questionario', args=[questionario.pk]),
                        url_saida=reverse('listar_questionarios_aluno'))


def _fluxo_prova(request, questionario, aberta, obter_tentativa, url_resultado, url_saida, extra=None):
    """Regras da prova, iguais para o aluno logado e para o respondente pelo link:
    bloqueio antes/depois do período, cronômetro (início + duração ou fechamento), tolerância
    no envio, correção no servidor, limite de 2 acessos e ordem aleatória fixa por tentativa.
    aberta: tentativa em andamento (ou None); obter_tentativa(agora): a que será aberta no GET."""
    extra = extra or {}
    agora = timezone.now()

    # Telas de bloqueio: antes de abrir e depois de fechar (sem tentativa em andamento)
    situacao = questionario.situacao(agora)
    if situacao == 'antes':
        return _tela_bloqueio(request, questionario, 'antes', extra=extra)
    if situacao == 'encerrado' and not aberta:
        return _tela_bloqueio(request, questionario, 'depois', extra=extra)

    questoes_list = list(questionario.questoes.prefetch_related('alternativas'))

    if aberta and aberta.inicio_tentativa is None:   # tentativas anteriores a este recurso / pelo link ainda não abertas
        aberta.inicio_tentativa = agora
        aberta.save(update_fields=['inicio_tentativa'])
    if aberta and aberta.semente is None:
        aberta.semente = _nova_semente()
        aberta.save(update_fields=['semente'])

    # Tempo esgotado com a prova ainda aberta (ex.: fechou a página): encerra sem respostas
    if aberta and request.method == 'GET' and aberta.prazo_final and agora > aberta.prazo_final:
        _corrigir_e_finalizar(aberta, questionario, questoes_list, None)
        return _tela_bloqueio(request, questionario, 'depois', tentativa=aberta, extra=extra)

    if request.method == 'POST':
        if not aberta:
            return redirect(request.path)
        prazo = aberta.prazo_final
        if prazo and agora > prazo + TOLERANCIA_ENVIO:
            _corrigir_e_finalizar(aberta, questionario, questoes_list, None)
            messages.error(request, "Suas respostas chegaram depois do fim do tempo e não puderam ser consideradas.")
            return redirect(url_saida)

        # Saída da página ainda em curso no envio automático (estava fora quando o tempo acabou)
        if request.POST.get('infracao_pendente') == InfracaoQuestionario.SAIU_DA_PAGINA:
            _registrar_infracao(aberta, InfracaoQuestionario.SAIU_DA_PAGINA, request.POST.get('infracao_questao'))
        _corrigir_e_finalizar(aberta, questionario, questoes_list, request.POST)

        if request.POST.get('tempo_esgotado') == '1':
            messages.warning(request, "O tempo acabou e suas respostas foram enviadas automaticamente.")
        else:
            messages.success(request, "Questionário enviado com sucesso!")
        return redirect(url_resultado)

    # GET: abre (ou retoma) a tentativa; o início fica gravado para o cronômetro
    tentativa = obter_tentativa(agora)
    tentativa.tentativas_iniciadas += 1
    tentativa.save(update_fields=['tentativas_iniciadas'])

    if tentativa.tentativas_iniciadas > 2:
        messages.error(request, "Você excedeu o limite de 2 acessos sem finalizar este questionário e foi bloqueado.")
        return redirect(url_saida)

    if tentativa.inicio_tentativa is None:
        tentativa.inicio_tentativa = agora
        tentativa.save(update_fields=['inicio_tentativa'])
    if tentativa.semente is None:
        tentativa.semente = _nova_semente()
        tentativa.save(update_fields=['semente'])
    questoes_list = _embaralhar_para_tentativa(questoes_list, tentativa.semente)

    return render(request, 'questoes/aluno_responder_questionario.html', {
        'questionario': questionario,
        'questoes_embaralhadas': questoes_list,
        'tentativas_restantes': 2 - tentativa.tentativas_iniciadas,
        'segundos_restantes': tentativa.segundos_restantes(agora),
        'desconto_por_infracao': DESCONTO_POR_INFRACAO,
        'infracoes_ate_agora': tentativa.infracoes.count(),
        'prazo_final': tentativa.prazo_final,
        'prazo_pela_duracao': bool(questionario.duracao_minutos) and (
            not questionario.data_fim or tentativa.prazo_final < questionario.data_fim),
        'tentativa': tentativa,
        **extra,
    })


def _nova_semente():
    import secrets
    return secrets.randbits(62)


def _embaralhar_para_tentativa(questoes, semente):
    """Ordem aleatória de questões e alternativas, mas fixa para a tentativa: parte da ordem
    por id e embaralha com a semente gravada nela. Recarregar a página mostra a mesma ordem;
    outro aluno (ou nova tentativa) recebe outra. A correção usa os ids, não as posições."""
    sorteio = random.Random(semente)
    questoes = sorted(questoes, key=lambda q: q.pk)
    sorteio.shuffle(questoes)
    for q in questoes:
        if q.tipo != 'DISSERTATIVA':
            alternativas = sorted(q.alternativas.all(), key=lambda a: a.pk)
            sorteio.shuffle(alternativas)
            q.alternativas_embaralhadas = alternativas
    return questoes


# Atraso aceito no envio depois do fim do tempo (rede lenta, envio automático no último segundo)
TOLERANCIA_ENVIO = datetime.timedelta(minutes=2)


def _corrigir_e_finalizar(tentativa, questionario, questoes, dados):
    """Grava as respostas (dados=None: tudo em branco), corrige as objetivas e finaliza a tentativa.
    A nota é calculada por _recalcular_nota. Retorna (nota_base, desconto, nota_final).
    Também grava o horário da entrega e o tempo ativo (total e por questão) medido na página."""
    agora = timezone.now()
    tempos = _tempos_enviados(dados, tentativa, questoes, agora)
    with transaction.atomic():
        tentativa.respostas.all().delete()
        for q in questoes:
            tempo = tempos.get(q.id) if tempos is not None else None
            if q.tipo == 'DISSERTATIVA':
                texto = dados.get(f'dissertativa_{q.id}') if dados else None
                RespostaQuestao.objects.create(tentativa=tentativa, questao=q, resposta_dissertativa=texto, correta=False,
                                               tempo_segundos=tempo)
                continue
            alt_id = (dados.get(f'questao_{q.id}') or '') if dados else ''
            # a alternativa precisa ser desta questão
            alternativa = next((a for a in q.alternativas.all() if str(a.pk) == str(alt_id)), None)
            correta = bool(alternativa and alternativa.correta)
            RespostaQuestao.objects.create(tentativa=tentativa, questao=q, alternativa_escolhida=alternativa, correta=correta,
                                           tempo_segundos=tempo)
        tentativa.finalizado = True
        tentativa.finalizado_em = agora
        tentativa.tempo_ativo_segundos = sum(tempos.values()) if tempos else None
        return _recalcular_nota(tentativa)


def _tempos_enviados(dados, tentativa, questoes, agora):
    """Lê o campo 'tempos' do envio: {"<id da questão>": segundos ativos}. É medido no navegador,
    então só serve como estatística (não entra na nota) e é conferido aqui: ids precisam ser
    desta prova, valores inteiros ≥ 0, e nenhuma questão (nem a soma) passa do tempo real
    decorrido desde o início da tentativa. Retorna {id: segundos}, ou None sem dados válidos."""
    import json
    bruto = dados.get('tempos') if dados else None
    if not bruto:
        return None
    try:
        recebido = json.loads(bruto)
    except (TypeError, ValueError):
        return None
    if not isinstance(recebido, dict):
        return None
    limite = None
    if tentativa.inicio_tentativa:
        limite = max(0, int((agora - tentativa.inicio_tentativa).total_seconds()))
    ids = {q.id for q in questoes}
    tempos = {}
    for chave, valor in list(recebido.items())[:500]:
        try:
            qid, seg = int(chave), int(float(valor))
        except (TypeError, ValueError, OverflowError):
            continue
        if qid in ids and seg >= 0:
            tempos[qid] = min(seg, limite) if limite is not None else seg
    if not tempos:
        return None
    total = sum(tempos.values())
    if limite is not None and total > limite and total:
        # soma maior que o tempo real (relógio adiantado, abas duplicadas): reduz na mesma proporção
        fator = limite / total
        tempos = {k: int(v * fator) for k, v in tempos.items()}
    for q in questoes:   # questão nunca aberta: 0 s (o envio só manda as que apareceram)
        tempos.setdefault(q.id, 0)
    return tempos


def _recalcular_nota(tentativa):
    """Recalcula e grava a nota da tentativa. Usada no envio e a cada correção de dissertativa.

    Regra (sempre no servidor; nada vem do navegador):
      nota base  = valor (no questionário) das objetivas acertadas
                 + nota atribuída pelo professor às dissertativas já corrigidas
      desconto   = 0,5 × número de infrações gravadas na tentativa (InfracaoQuestionario)
      nota final = nota base − desconto, com piso 0,00, arredondada a 2 casas (meio para cima)
    Dissertativas ainda não corrigidas valem 0 até a correção.
    Retorna (nota_base, desconto, nota_final) como Decimal."""
    valores = {item.questao_id: Decimal(item.nota) for item in tentativa.questionario.itens.all()}
    soma = Decimal('0')
    for r in tentativa.respostas.select_related('questao'):
        if r.questao.tipo == 'DISSERTATIVA':
            if r.corrigida and r.nota_atribuida is not None:
                soma += r.nota_atribuida
        elif r.correta:
            soma += valores.get(r.questao_id, Decimal('1'))
    duas_casas = Decimal('0.01')
    nota_base = soma.quantize(duas_casas, ROUND_HALF_UP)
    desconto = (DESCONTO_POR_INFRACAO * tentativa.infracoes.count()).quantize(duas_casas, ROUND_HALF_UP)
    nota_final = max(Decimal('0.00'), nota_base - desconto)
    tentativa.nota_base = nota_base
    tentativa.desconto_infracoes = desconto
    tentativa.nota_obtida = nota_final
    tentativa.save()
    return nota_base, desconto, nota_final


# Um mesmo evento contínuo (ex.: segurar F12, várias janelas de impressão seguidas) conta uma vez só
INTERVALO_MIN_INFRACAO = datetime.timedelta(seconds=10)


def _registrar_infracao(tentativa, tipo, questao_id=None):
    """Grava a infração, a menos que a mesma já tenha sido gravada há menos de 10 s. Retorna True se gravou.
    questao_id: questão que estava na tela (só é aceita se for desta prova)."""
    recente = tentativa.infracoes.filter(tipo=tipo, momento__gte=timezone.now() - INTERVALO_MIN_INFRACAO).exists()
    if recente:
        return False
    questao = None
    if questao_id and str(questao_id).isdigit():
        questao = tentativa.questionario.questoes.filter(pk=int(questao_id)).first()
    InfracaoQuestionario.objects.create(tentativa=tentativa, tipo=tipo, questao=questao)
    return True


@login_required
@user_passes_test(eh_aluno)
@require_POST
def registrar_infracao_questionario(request, pk):
    """Chamado pelo JS da prova a cada infração. Só vale para a tentativa em andamento do próprio aluno."""
    questionario = get_object_or_404(Questionario, pk=pk)
    tipo = request.POST.get('tipo')
    if tipo not in dict(InfracaoQuestionario.TIPOS):
        return JsonResponse({'erro': 'tipo inválido'}, status=400)
    tentativa = TentativaQuestionario.objects.filter(
        questionario=questionario, aluno=request.user, finalizado=False).first()
    return _responder_infracao(tentativa, tipo, request.POST.get('questao'))


def _responder_infracao(tentativa, tipo, questao_id=None):
    if not tentativa:
        return JsonResponse({'erro': 'nenhuma tentativa em andamento'}, status=409)
    gravou = _registrar_infracao(tentativa, tipo, questao_id)
    return JsonResponse({
        'registrada': gravou,
        'total': tentativa.infracoes.count(),
        'desconto_por_infracao': str(DESCONTO_POR_INFRACAO),
    })


# 3.3b Resultado imediato (aluno): acertos/erros e infrações, sem gabarito
@login_required
@user_passes_test(eh_aluno)
def resultado_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk)
    tentativa = get_object_or_404(TentativaQuestionario, questionario=questionario, aluno=request.user, finalizado=True)
    return render(request, 'questoes/aluno_resultado_questionario.html', _contexto_resultado(questionario, tentativa))


def _contexto_resultado(questionario, tentativa):
    """Acertos/erros/em branco, infrações e nota da tentativa (tela de resultado, sem gabarito)."""
    questoes = list(questionario.questoes.prefetch_related('alternativas'))
    if tentativa.semente is not None:   # mesma numeração que o aluno viu na prova
        questoes = _embaralhar_para_tentativa(questoes, tentativa.semente)
    respostas = {r.questao_id: r for r in tentativa.respostas.all()}
    valores_q = {item.questao_id: item.nota for item in questionario.itens.all()}

    itens, acertos, erros, em_branco, dissertativas = [], 0, 0, 0, 0
    for numero, q in enumerate(questoes, start=1):
        r = respostas.get(q.pk)
        if q.tipo == 'DISSERTATIVA':
            situacao = 'corrigida' if r and r.corrigida else 'dissertativa'; dissertativas += 1
        elif not r or not r.alternativa_escolhida_id:
            situacao = 'branco'; em_branco += 1
        elif r.correta:
            situacao = 'acerto'; acertos += 1
        else:
            situacao = 'erro'; erros += 1
        itens.append({'numero': numero, 'questao': q, 'situacao': situacao, 'resposta': r,
                      'valor': valores_q.get(q.pk)})

    infracoes = list(tentativa.infracoes.all())
    por_tipo = {}
    for i in infracoes:
        por_tipo[i.get_tipo_display()] = por_tipo.get(i.get_tipo_display(), 0) + 1

    nota_base = tentativa.nota_base if tentativa.nota_base is not None else tentativa.nota_obtida
    return {
        'questionario': questionario,
        'tentativa': tentativa,
        'itens': itens,
        'acertos': acertos, 'erros': erros, 'em_branco': em_branco, 'dissertativas': dissertativas,
        'dissertativas_pendentes': sum(1 for i in itens if i['situacao'] == 'dissertativa'),
        'objetivas': acertos + erros + em_branco,
        'infracoes': infracoes,
        'infracoes_por_tipo': sorted(por_tipo.items()),
        'nota_base': nota_base,
        'desconto_por_infracao': DESCONTO_POR_INFRACAO,
    }


def _tela_bloqueio(request, questionario, tipo, tentativa=None, extra=None):
    """Tela dedicada quando o questionário ainda não abriu ('antes') ou já fechou ('depois')."""
    contexto = {'questionario': questionario, 'tipo': tipo, 'tentativa': tentativa, **(extra or {})}
    if tipo == 'antes':
        contexto['segundos_para_abrir'] = max(0, int((questionario.data_inicio - timezone.now()).total_seconds()))
    return render(request, 'questoes/aluno_questionario_bloqueado.html', contexto)


# 3.4 Revisar Questionário (aluno)
@login_required
@user_passes_test(eh_aluno)
def revisar_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk)
    
    tentativa = get_object_or_404(
        TentativaQuestionario, 
        questionario=questionario, 
        aluno=request.user, 
        finalizado=True
    )
    
    if not questionario.liberar_revisao:
        messages.info(request, "A revisão detalhada (com gabarito) ainda não foi liberada pelo professor. Abaixo está o seu resultado.")
        return redirect('resultado_questionario', pk=questionario.pk)
    
    return render(request, 'questoes/aluno_revisar_questionario.html', _contexto_revisao(questionario, tentativa))


# ==========================================
# SEÇÃO 4: QUIZ
# ==========================================

# 4.1 Configurar Quiz
@login_required
@user_passes_test(eh_professor)
def configurar_quiz(request, aula_id):
    from academico.models import Aula
    aula = aula_do_professor(request, aula_id)  # só o professor dono da disciplina
    
    questoes_disponiveis = Questao.objects.filter(disciplina=aula.disciplina, criador=request.user)
    
    quiz, created = QuizCapitulo.objects.get_or_create(
        aula=aula,
        defaults={'titulo': f"Quiz - {aula.titulo}"}
    )

    if request.method == 'POST':
        titulo = request.POST.get('titulo')
        questoes_ids = request.POST.getlist('questoes_selecionadas')

        quiz.titulo = titulo
        quiz.save()
        quiz.questoes.set(questoes_ids)

        messages.success(request, "Quiz configurado com sucesso!")
        return redirect('configurar_quiz', aula_id=aula.pk)

    return render(request, 'questoes/configurar_quiz.html', {
        'aula': aula,
        'quiz': quiz,
        'questoes_disponiveis': questoes_disponiveis
    })

# 4.2 Responder quiz (aluno)
@login_required
@user_passes_test(eh_aluno)
def responder_quiz(request, quiz_pk):
    quiz = get_object_or_404(QuizCapitulo.objects.select_related('aula__disciplina'), pk=quiz_pk)
    if not quiz.aula:
        raise Http404
    exigir_acesso_a_aula(request, quiz.aula)  # aluno matriculado e aula publicada (ou o próprio professor)
    questoes = list(quiz.questoes.all())
    total_questoes = len(questoes)

    if total_questoes == 0:
        messages.error(request, "Este quiz ainda não possui questões cadastradas.")
        return redirect('listar_questionarios_aluno')

    tentativa, _ = TentativaQuiz.objects.get_or_create(
        quiz=quiz,
        aluno=request.user,
        finalizado=False
    )

    respostas_existentes = RespostaQuestaoQuiz.objects.filter(tentativa=tentativa)
    respondidas_ids = list(respostas_existentes.values_list('questao_id', flat=True))

    questao_atual = None
    for q in questoes:
        if q.id not in respondidas_ids:
            questao_atual = q
            break

    if not questao_atual:
        tentativa.finalizado = True
        tentativa.acertos = respostas_existentes.filter(correta=True).count()
        tentativa.erros = respostas_existentes.filter(correta=False).count()
        tentativa.save()

        return render(request, 'questoes/quiz_resultado.html', {
            'quiz': quiz,
            'tentativa': tentativa,
            'respostas': respostas_existentes
        })

    if request.method == 'POST':
        alt_id = request.POST.get('alternativa_id')
        if not alt_id:
            messages.error(request, "Você precisa selecionar uma alternativa.")
            return redirect('responder_quiz', quiz_pk=quiz.pk)

        # Só vale uma alternativa da questão que está na tela (senão bastaria enviar o id de outra correta)
        alternativa = get_object_or_404(Alternativa, pk=alt_id if str(alt_id).isdigit() else None,
                                        questao=questao_atual)
        correta = alternativa.correta

        RespostaQuestaoQuiz.objects.create(
            tentativa=tentativa,
            questao=questao_atual,
            alternativa_escolhida=alternativa,
            correta=correta
        )

        request.session[f'quiz_{quiz.pk}_ultima_resposta'] = {
            'questao_id': questao_atual.pk,
            'alternativa_id': alternativa.pk,
            'correta': correta
        }
        
        return redirect('quiz_feedback', quiz_pk=quiz.pk)

    alternativas_list = list(questao_atual.alternativas.all())
    random.shuffle(alternativas_list)

    return render(request, 'questoes/quiz_responder.html', {
        'quiz': quiz,
        'questao': questao_atual,
        'alternativas': alternativas_list,
        'progresso_atual': len(respondidas_ids) + 1,
        'total_questoes': total_questoes
    })

# 4.3 Resultado do Quiz (aluno - Feedback)
@login_required
@user_passes_test(eh_aluno)
def quiz_feedback(request, quiz_pk):
    quiz = get_object_or_404(QuizCapitulo.objects.select_related('aula__disciplina'), pk=quiz_pk)
    if not quiz.aula:
        raise Http404
    exigir_acesso_a_aula(request, quiz.aula)  # aluno matriculado e aula publicada (ou o próprio professor)
    dados = request.session.pop(f'quiz_{quiz.pk}_ultima_resposta', None)
    
    if not dados:
        return redirect('responder_quiz', quiz_pk=quiz.pk)
        
    questao = get_object_or_404(Questao, pk=dados['questao_id'])
    alternativa_escolhida = get_object_or_404(Alternativa, pk=dados['alternativa_id'])
    
    return render(request, 'questoes/quiz_feedback_pergunta.html', {
        'quiz': quiz,
        'questao': questao,
        'alternativa_escolhida': alternativa_escolhida,
        'correta': dados['correta'],
        'alternativa_correta': questao.alternativas.filter(correta=True).first()
    })

# 4.4 Excluir Quiz
@login_required
@user_passes_test(eh_professor)
def excluir_quiz(request, quiz_pk):
    quiz = get_object_or_404(QuizCapitulo.objects.select_related('aula__disciplina'), pk=quiz_pk)
    if not (quiz.aula and eh_dono_ou_staff(request.user, quiz.aula.disciplina.professor_id)):
        raise Http404
    disciplina_id = quiz.aula.disciplina.pk
    if request.method == 'POST':
        quiz.delete()
        messages.success(request, "Quiz removido com sucesso!")
    return redirect('verificar_quizzes_disciplina', disciplina_id=disciplina_id)