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
    TentativaQuiz, RespostaQuestaoQuiz, ExcecaoAlunoQuestionario
)
from .forms import QuestaoForm, AlternativaFormSet, MINIMO_ALTERNATIVAS, rotulos_de_capitulos
from .models import MAXIMO_ALTERNATIVAS
from django.core.exceptions import ValidationError
from django.db import transaction
from academico.models import Aluno, Disciplina
from django.utils import timezone

import random
import csv
import re
from django.http import HttpResponse
from io import TextIOWrapper
from django.db.models import Count

from urllib.parse import urlencode #Para voltar ao último filtro

def eh_professor(user):
    return user.is_authenticated and (user.is_staff or getattr(user, 'tipo_usuario', None) == 'PROFESSOR')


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
                                  if re.fullmatch(r'alt(\d+)', k) and int(k[3:]) > MAXIMO_ALTERNATIVAS and v.strip()]
                    if excedentes:
                        erros_linha.append(f"Linha {index}: no máximo {MAXIMO_ALTERNATIVAS} alternativas "
                                           f"(coluna {sorted(excedentes, key=lambda k: int(k[3:]))[0]} preenchida).")
                        continue

                    alternativas = []
                    for i in range(1, MAXIMO_ALTERNATIVAS + 1):
                        alt_texto = (row.get(f'alt{i}') or '').strip()
                        if alt_texto:
                            correta = str(row.get(f'correta{i}', '')).strip().lower() in ['1', 'true', 'sim', 's', 'yes']
                            alternativas.append((alt_texto, correta))

                    # Mesmas regras do formulário para questões objetivas
                    if tipo != 'DISSERTATIVA':
                        minimo = MINIMO_ALTERNATIVAS.get(tipo, 2)
                        corretas = sum(1 for _, c in alternativas if c)
                        if len(alternativas) < minimo:
                            erros_linha.append(f"Linha {index}: precisa de pelo menos {minimo} alternativas.")
                            continue
                        if corretas != 1:
                            erros_linha.append(f"Linha {index}: marque exatamente uma alternativa correta (encontradas: {corretas}).")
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
                        Alternativa.objects.bulk_create([
                            Alternativa(questao=questao, texto=texto, correta=correta)
                            for texto, correta in alternativas
                        ])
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
    disciplinas = Disciplina.objects.filter(professor=request.user)
    
    param_disciplina = request.GET.get('disciplina', '')
    param_tema = request.GET.get('tema', '')
    param_subtema = request.GET.get('subtema', '')
    param_tipo = request.GET.get('tipo', '')
    
    questoes = []
    if param_disciplina:
        questoes = Questao.objects.filter(disciplina_id=param_disciplina, criador=request.user)
        if param_tema:
            questoes = questoes.filter(tema__icontains=param_tema)
        if param_subtema:
            questoes = questoes.filter(subtema__icontains=param_subtema)
        if param_tipo:
            questoes = questoes.filter(tipo=param_tipo)

    if request.method == 'POST':
        titulo = request.POST.get('titulo')
        disciplina_id = request.POST.get('disciplina')
        questoes_ids = request.POST.getlist('questoes_selecionadas')

        if not titulo or not disciplina_id:
            messages.error(request, "Preencha o título e selecione a disciplina.")
            return redirect('criar_questionario')

        if not questoes_ids:
            messages.error(request, "Você deve selecionar ao menos uma questão para o questionário.")
            return redirect('criar_questionario')

        questionario = Questionario.objects.create(
            titulo=titulo,
            disciplina_id=disciplina_id,
            criador=request.user
        )

        for q_id in questoes_ids:
            nota_str = request.POST.get(f'nota_questao_{q_id}', '1.0')
            try:
                nota_val = float(nota_str)
            except ValueError:
                nota_val = 1.0
            
            QuestaoQuestionario.objects.create(
                questionario=questionario,
                questao_id=q_id,
                nota=nota_val
            )

        messages.success(request, "Questionário criado com sucesso!")
        return redirect('listar_questionarios')

    return render(request, 'questoes/criar_questionario.html', {
        'disciplinas': disciplinas,
        'questoes': questoes,
        'param_disciplina': param_disciplina,
        'param_tema': param_tema,
        'param_subtema': param_subtema,
        'param_tipo': param_tipo,
    })

# 2.2 Listagem de questionários
@login_required
@user_passes_test(eh_professor)
def listar_questionarios(request):
    disciplinas = Disciplina.objects.all()
    questionarios = Questionario.objects.filter(criador=request.user).order_by('-data_criacao')
    
    disciplina_id = request.GET.get('disciplina')
    if disciplina_id:
        questionarios = questionarios.filter(disciplina_id=disciplina_id)

    return render(request, 'questoes/listar_questionarios.html', {
        'questionarios': questionarios,
        'disciplinas': disciplinas,
        'param_disciplina': disciplina_id,
    })

# 2.3 Detalhes do questionário
@login_required
@user_passes_test(eh_professor)
def detalhe_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    
    from academico.models import Turma
    turmas = Turma.objects.all()
    if questionario.disciplina:
        turmas = turmas.filter(disciplinas=questionario.disciplina)

    if request.method == 'POST':
        data_inicio = request.POST.get('data_inicio')
        data_fim = request.POST.get('data_fim')
        turmas_ids = request.POST.getlist('turmas_selecionadas')
        liberar_revisao = request.POST.get('liberar_revisao') == 'on'
        
        questionario.data_inicio = data_inicio if data_inicio else None
        questionario.data_fim = data_fim if data_fim else None
        questionario.liberar_revisao = liberar_revisao
        
        if turmas_ids:
            questionario.turmas.set(turmas_ids)
        else:
            questionario.turmas.clear()
            
        questionario.save()

        for qq in questionario.itens.all():
            nota_str = request.POST.get(f'nota_questao_{qq.questao.id}')
            if nota_str is not None:
                try:
                    qq.nota = float(nota_str.replace(',', '.'))
                    qq.save()
                except ValueError:
                    pass

        messages.success(request, "Configurações e notas das questões salvas com sucesso!")
        return redirect('detalhe_questionario', pk=questionario.pk)

    return render(request, 'questoes/detalhe_questionario.html', {
        'questionario': questionario,
        'turmas': turmas
    })

# 2.4 Excluir questionário
@login_required
@user_passes_test(eh_professor)
def excluir_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    if request.method == 'POST':
        questionario.delete()
        messages.success(request, "Questionário excluído com sucesso!")
        return redirect('listar_questionarios')
    # A exclusão é feita pelo formulário (POST) da lista; o template de confirmação nunca existiu
    return redirect('listar_questionarios')

# 2.5 Gerenciar questionários
@login_required
@user_passes_test(eh_professor)
def gerenciar_questionarios(request):
    questionarios = Questionario.objects.filter(criador=request.user).order_by('-data_criacao')
    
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

# 2.7 Exibir notas do aluno no questionário
@login_required
@user_passes_test(eh_professor)
def notas_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    turmas = questionario.turmas.all()
    
    tentativas = TentativaQuestionario.objects.filter(questionario=questionario)
    tentativas_por_aluno = {t.aluno_id: t for t in tentativas}

    dados_turmas = []
    for turma in turmas:
        alunos_turma = turma.alunos_na_turma.all()
        alunos_com_notas = []
        for aluno_obj in alunos_turma:
            user_aluno = aluno_obj.user
            tentativa = tentativas_por_aluno.get(user_aluno.id)
            
            status = "Não respondido"
            if tentativa:
                if tentativa.finalizado:
                    status = "Respondido"
                elif tentativa.tentativas_iniciadas > 2:
                    status = "Bloqueado"
                else:
                    status = "Em andamento"

            alunos_com_notas.append({
                'aluno': aluno_obj,
                'tentativa': tentativa,
                'status': status,
                'tentativas_iniciadas': tentativa.tentativas_iniciadas if tentativa else 0,
                'nota': tentativa.nota_obtida if tentativa and tentativa.finalizado else None
            })
        dados_turmas.append({
            'turma': turma,
            'alunos': alunos_com_notas
        })

    return render(request, 'questoes/notas_questionario.html', {
        'questionario': questionario,
        'dados_turmas': dados_turmas,
    })

# 2.8 Liberar nova tentativa de resposta do questionário
@login_required
@user_passes_test(eh_professor)
def liberar_tentativa_aluno(request, questionario_pk, aluno_user_id):
    questionario = get_object_or_404(Questionario, pk=questionario_pk, criador=request.user)
    
    tentativa = TentativaQuestionario.objects.filter(
        questionario=questionario, 
        aluno_id=aluno_user_id
    ).first()

    if tentativa:
        tentativa.tentativas_iniciadas = 0
        tentativa.finalizado = False
        tentativa.save()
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
    
    respostas_dict = {r.questao_id: r for r in tentativa.respostas.all()}
    
    questoes_com_respostas = []
    for q in questionario.questoes.all():
        alternativa_correta = q.alternativas.filter(correta=True).first() if q.tipo != 'DISSERTATIVA' else None
        questoes_com_respostas.append({
            'questao': q,
            'resposta': respostas_dict.get(q.pk),
            'alternativa_correta': alternativa_correta
        })

    return render(request, 'questoes/aluno_revisar_questionario.html', {
        'questionario': questionario,
        'tentativa': tentativa,
        'questoes_com_respostas': questoes_com_respostas,
        'visualizacao_professor': True
    })

# 2.12 Configurar público-alvo / exceções do questionário
@login_required
@user_passes_test(eh_professor)
def configurar_publico_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    from academico.models import Aluno

    turmas_questionario = questionario.turmas.all()
    alunos_disponiveis = Aluno.objects.filter(turmas__in=turmas_questionario).distinct().select_related('user')

    if request.method == 'POST':
        modo_aplicacao = request.POST.get('modo_aplicacao', 'turma')
        
        if modo_aplicacao == 'turma':
            questionario.excecoes_alunos.all().delete()
            messages.success(request, "Questionário configurado para toda a turma.")
        else:
            alunos_selecionados = request.POST.getlist('alunos_selecionados')
            questionario.excecoes_alunos.all().delete()
            for aluno_id in alunos_selecionados:
                ExcecaoAlunoQuestionario.objects.create(
                    questionario=questionario,
                    aluno_id=aluno_id
                )
            messages.success(request, "Alunos específicos configurados com sucesso!")

        return redirect('detalhe_questionario', pk=questionario.pk)

    excecoes_atuais = list(questionario.excecoes_alunos.values_list('aluno_id', flat=True))
    modo_atual = 'aluno' if excecoes_atuais else 'turma'

    return render(request, 'questoes/configurar_publico.html', {
        'questionario': questionario,
        'alunos_disponiveis': alunos_disponiveis,
        'excecoes_atuais': excecoes_atuais,
        'modo_atual': modo_atual,
    })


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
    turmas_aluno = perfil_aluno.turmas.all() if perfil_aluno else []

    questionarios = Questionario.objects.filter(turmas__in=turmas_aluno).distinct().order_by('-data_criacao')
    
    tentativas = TentativaQuestionario.objects.filter(aluno=request.user, finalizado=True)
    tentativas_dict = {t.questionario_id: t for t in tentativas}

    for q in questionarios:
        q.tentativa_aluno = tentativas_dict.get(q.pk)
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
    
    tentativa_finalizada = TentativaQuestionario.objects.filter(
        questionario=questionario, 
        aluno=request.user, 
        finalizado=True
    ).first()
    
    if tentativa_finalizada:
        messages.warning(request, "Você já finalizou este questionário.")
        return redirect('listar_questionarios_aluno')

    tentativa, criado = TentativaQuestionario.objects.get_or_create(
        questionario=questionario,
        aluno=request.user,
        finalizado=False,
        defaults={'tentativas_iniciadas': 1}
    )

    if not criado:
        if request.method == 'GET':
            tentativa.tentativas_iniciadas += 1
            tentativa.save()

    if tentativa.tentativas_iniciadas > 2:
        messages.error(request, "Você excedeu o limite de 2 acessos sem finalizar este questionário e foi bloqueado.")
        return redirect('listar_questionarios_aluno')

    questoes_list = list(questionario.questoes.all())
    random.shuffle(questoes_list)

    for q in questoes_list:
        if q.tipo != 'DISSERTATIVA':
            alternativas_list = list(q.alternativas.all())
            random.shuffle(alternativas_list)
            q.alternativas_embaralhadas = alternativas_list

    if request.method == 'POST':
        nota_obtida = 0.0
        total_infracoes_abas = int(request.POST.get('total_infracoes_abas', 0))
        
        tentativa.respostas.all().delete()

        mapa_notas = {item.questao_id: float(item.nota) for item in questionario.itens.all()}

        for q in questoes_list:
            valor_questao = mapa_notas.get(q.id, 1.0)

            if q.tipo == 'DISSERTATIVA':
                texto_resp = request.POST.get(f'dissertativa_{q.id}')
                RespostaQuestao.objects.create(
                    tentativa=tentativa,
                    questao=q,
                    resposta_dissertativa=texto_resp,
                    correta=False
                )
            else:
                alt_id = request.POST.get(f'questao_{q.id}')
                if alt_id:
                    alternativa = get_object_or_404(Alternativa, pk=alt_id)
                    correta = alternativa.correta
                    if correta:
                        nota_obtida += valor_questao
                    RespostaQuestao.objects.create(
                        tentativa=tentativa,
                        questao=q,
                        alternativa_escolhida=alternativa,
                        correta=correta
                    )
                else:
                    RespostaQuestao.objects.create(
                        tentativa=tentativa,
                        questao=q,
                        correta=False
                    )

        nota_base = nota_obtida
        desconto = total_infracoes_abas * 0.8
        nota_final = max(0.0, nota_base - desconto)

        tentativa.nota_obtida = nota_final
        tentativa.finalizado = True
        tentativa.save()

        if total_infracoes_abas > 0:
            messages.warning(request, f"Questionário enviado! Nota base: {nota_base:.1f} | Desconto por sair da aba ({total_infracoes_abas}x): -{desconto:.1f} | Nota Final: {nota_final:.1f}")
        else:
            messages.success(request, "Questionário enviado com sucesso!")

        return redirect('revisar_questionario', pk=questionario.pk)

    return render(request, 'questoes/aluno_responder_questionario.html', {
        'questionario': questionario,
        'questoes_embaralhadas': questoes_list,
        'tentativas_restantes': 2 - tentativa.tentativas_iniciadas,
    })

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
        messages.warning(request, "A revisão deste questionário ainda não foi liberada pelo professor.")
        return redirect('listar_questionarios_aluno')
    
    respostas_dict = {r.questao_id: r for r in tentativa.respostas.all()}
    
    questoes_com_respostas = []
    for q in questionario.questoes.all():
        alternativa_correta = q.alternativas.filter(correta=True).first() if q.tipo != 'DISSERTATIVA' else None
        questoes_com_respostas.append({
            'questao': q,
            'resposta': respostas_dict.get(q.pk),
            'alternativa_correta': alternativa_correta
        })

    return render(request, 'questoes/aluno_revisar_questionario.html', {
        'questionario': questionario,
        'tentativa': tentativa,
        'questoes_com_respostas': questoes_com_respostas,
    })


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

        alternativa = get_object_or_404(Alternativa, pk=alt_id)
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