# Path: views/disciplinas.py
# Módulo responsável pelo gerenciamento de disciplinas, incluindo CRUD completo, controle de acesso de alunos e professores, exportação/importação da disciplina completa (pacote .zip, também usado como backup ao excluir), monitoramento de progresso individual e gestão do quadro de avisos e eventos das turmas.

import logging
from .. import impressao_visual
from django.contrib.auth.decorators import user_passes_test
from ..permissoes import eh_professor_ou_staff
from django.shortcuts import render, get_object_or_404, redirect
from ..permissoes import disciplina_do_professor
from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import HttpResponse, JsonResponse
from django.core.exceptions import PermissionDenied
from django.core.serializers import serialize
from django.contrib import messages
from django.db import transaction
from django.urls import reverse
from django.conf import settings
from academico.forms import EventoForm


# Importações dos seus módulos locais
from ..models import Disciplina, Aula, Aluno, Turma, Aviso, Evento, AreaConhecimento
from ..forms import DisciplinaForm
from usuarios.views import eh_professor
from .academico import verificar_senha_e_executar


logger = logging.getLogger(__name__)







# --- Disciplinas ---

def _contexto_form_disciplina(request, form, disciplina=None):
    """Formulário de disciplina + centro de ícones. Na criação, a prévia usa o gradiente que o save()
    vai atribuir (a mesma regra de gradientes.escolher); na edição, o gradiente da disciplina."""
    from .. import gradientes, icones
    if disciplina is not None:
        gradiente = disciplina.gradiente
    else:
        outras = Disciplina.objects.all()
        gradiente = gradientes.escolher(outras.filter(professor=request.user).values_list('gradiente', flat=True),
                                        outras.values_list('gradiente', flat=True))
    icone = form['icone'].value() or (disciplina.icone if disciplina else '') or icones.ICONE_PADRAO
    return {'form': form, 'disciplina': disciplina, 'gradiente_previa': gradientes.css(gradiente),
            'categorias_icones': icones.por_categoria(), 'icone_atual': icone if icones.valido(icone) else icones.ICONE_PADRAO,
            'icone_padrao': icones.ICONE_PADRAO}


@login_required
@user_passes_test(eh_professor_ou_staff)
def criar_disciplina(request):
    form = DisciplinaForm(request.POST or None, user=request.user)
    if request.method == 'POST' and form.is_valid():
        d = form.save(commit=False)
        d.professor = request.user
        d.save()   # o gradiente é atribuído aqui, automaticamente (independe do ícone)
        messages.success(request, f"Disciplina “{d.nome}” criada.")
        return redirect('detalhes_disciplina', pk=d.uuid)
    return render(request, 'academico/disciplinas/criar_disciplina.html', _contexto_form_disciplina(request, form))

@login_required
@user_passes_test(eh_professor_ou_staff)
def listar_disciplinas(request):
    """Disciplinas do professor agrupadas por área; cada card usa o gradiente salvo na disciplina."""
    from django.db.models import Count, Q
    disciplinas = (Disciplina.objects.filter(professor=request.user).select_related('area')
                   .annotate(n_aulas=Count('aulas', distinct=True),
                             n_publicadas=Count('aulas', filter=Q(aulas__publicado=True), distinct=True),
                             n_turmas=Count('turmas', distinct=True))
                   .order_by('area__nome', 'nome'))
    # Filtro do topo: ?filtro=concluidas mostra só as concluídas; sem filtro, todas
    filtro = 'concluidas' if request.GET.get('filtro') == 'concluidas' else 'todas'
    total_todas = Disciplina.objects.filter(professor=request.user).count()
    total_concluidas = Disciplina.objects.filter(professor=request.user, concluida=True).count()
    if filtro == 'concluidas':
        disciplinas = disciplinas.filter(concluida=True)
    disciplinas_por_area = {}
    for d in disciplinas:
        disciplinas_por_area.setdefault(d.area.nome if d.area else "Sem área definida", []).append(d)
    return render(request, 'academico/disciplinas/lista_disciplinas.html', {
        'disciplinas_por_area': disciplinas_por_area, 'total': len(disciplinas), 'filtro': filtro,
        'total_todas': total_todas, 'total_concluidas': total_concluidas})



@login_required
def detalhes_disciplina(request, pk):
    disciplina = get_object_or_404(Disciplina, pk=pk)
    e_autor = (request.user == disciplina.professor or request.user.is_staff)
    e_aluno = Aluno.objects.filter(user=request.user, turmas__disciplinas=disciplina).exists()
    
    if not e_autor and not e_aluno:
        raise PermissionDenied("Você não tem acesso a esta disciplina.")
    if not e_autor:
        from ..permissoes import exigir_conteudo_disponivel
        exigir_conteudo_disponivel(disciplina)

    # Se for aluno, buscamos as aulas que ele marcou como lidas
    aulas_lidas_ids = []
    if e_aluno:
        # Import local ou no topo para evitar dependência circular
        from academico.models import AulaLida
        aluno = Aluno.objects.get(user=request.user)
        aulas_lidas_ids = AulaLida.objects.filter(aluno=aluno, aula__disciplina=disciplina).values_list('aula_id', flat=True)

    # Painel do professor: cada aula com Recursos, Slides e Publicação
    aulas_gestao = disciplina.aulas.order_by('ordem') if e_autor else []

    return render(request, 'academico/disciplinas/detalhes_disciplina.html', {
        'disciplina': disciplina,
        'e_autor': e_autor,
        'aulas_lidas_ids': aulas_lidas_ids, # Passamos a lista de IDs para o template
        'aulas_gestao': aulas_gestao,
    })

@login_required
@user_passes_test(eh_professor_ou_staff)
def editar_disciplina(request, pk):
    disciplina = disciplina_do_professor(request, pk, editar=True)  # só o dono; concluída: reabrir antes
    
    form = DisciplinaForm(request.POST or None, instance=disciplina, user=disciplina.professor)
    if request.method == 'POST' and form.is_valid():
        disciplina_salva = form.save()   # gradiente já existe e não muda ao trocar o ícone
        return render(request, 'academico/disciplinas/disciplina_editada_detalhe.html', {
            'disciplina': disciplina_salva
        })
    return render(request, 'academico/disciplinas/criar_disciplina.html',
                  _contexto_form_disciplina(request, form, disciplina))


# Rótulos legíveis das relações da disciplina e das aulas (o verbose_name de alguns modelos é técnico)
_ROTULOS_IMPACTO = {
    'turmas': 'Turmas vinculadas', 'aulas': 'Aulas (capítulos)', 'notas_disciplina': 'Notas de alunos',
    'questoes': 'Questões do banco ligadas à disciplina', 'questionario_set': 'Questionários',
    'partidaquiz_set': 'Partidas de quiz ao vivo', 'provas': 'Provas vinculadas',
    'registros_notas': 'Registros de notas', 'horarios_aula': 'Horários de aula',
    'periodos_planejamento': 'Períodos de planejamento', 'planos_aula': 'Planos de aula',
    'videos': 'Vídeos (recursos da aula)', 'pdfs': 'PDFs (recursos da aula)', 'links_uteis': 'Links úteis (recursos da aula)',
    'quizzes': 'Quizzes dos capítulos', 'comentarios_contextuais': 'Comentários nas aulas', 'aulalida_set': 'Leituras registradas pelos alunos',
}


def _efeito_exclusao(rel):
    if rel.many_to_many:
        return 'perde o vínculo'
    from django.db.models import CASCADE
    return 'será apagado' if rel.on_delete is CASCADE else 'perde o vínculo'


def resumo_impacto_exclusao(disciplina):
    """O que a exclusão da disciplina leva junto: percorre as relações do modelo (Disciplina e Aula),
    para que um vínculo novo no futuro apareça aqui sem precisar lembrar de atualizar esta lista."""
    import re
    from django.db.models import Count
    itens = []
    for rel in Disciplina._meta.related_objects:
        nome = rel.get_accessor_name()
        total = getattr(disciplina, nome).count()
        if total:
            itens.append({'rotulo': _ROTULOS_IMPACTO.get(nome, str(rel.related_model._meta.verbose_name_plural).capitalize()),
                          'total': total, 'efeito': _efeito_exclusao(rel)})
    aulas = disciplina.aulas.all()
    for rel in Aula._meta.related_objects:
        nome = rel.get_accessor_name()
        total = rel.related_model.objects.filter(**{f'{rel.field.name}__disciplina': disciplina}).count()
        if total:
            itens.append({'rotulo': _ROTULOS_IMPACTO.get(nome, str(rel.related_model._meta.verbose_name_plural).capitalize()),
                          'total': total, 'efeito': _efeito_exclusao(rel)})
    n_imagens = sum(len(re.findall(r'!\[[^\]]*\]\(', a.conteudo or '')) for a in aulas)
    if n_imagens:
        itens.insert(1, {'rotulo': 'Imagens usadas nos textos das aulas', 'total': n_imagens, 'efeito': 'será apagado'})
    return itens


@login_required
@user_passes_test(eh_professor_ou_staff)
def excluir_disciplina(request, pk):
    """Exclusão com resumo do impacto e senha do professor. Disciplina concluída exige, além da senha,
    digitar o código da disciplina e marcar a ciência. Antes de apagar, baixa o backup completo (.zip)."""
    from ..forms import ConfirmarSenhaProfessorForm
    disciplina = disciplina_do_professor(request, pk)  # só o professor dono (404 para os demais)
    form = ConfirmarSenhaProfessorForm(request.POST or None, usuario=request.user,
                                       erro_senha="Senha incorreta. A disciplina não foi excluída.")
    erros_extra = []
    if request.method == 'POST':
        if disciplina.concluida:
            if (request.POST.get('confirmar_codigo') or '').strip().upper() != (disciplina.codigo or '').upper():
                erros_extra.append(f"Digite o código {disciplina.codigo} para confirmar a exclusão desta disciplina concluída.")
            if not request.POST.get('ciente'):
                erros_extra.append("Marque a caixa confirmando que entende o que será apagado.")
        if form.is_valid() and not erros_extra:
            # Backup = o mesmo pacote completo de "Exportar Disciplina" (aulas, imagens e Recursos da Aula),
            # que pode ser reimportado. Sem baixar cópias dos PDFs aqui: os links dos PDFs vão no pacote.
            from ..exportacao import gerar_zip_disciplina
            conteudo, nome_arquivo = gerar_zip_disciplina(disciplina, baixar_pdfs=False)
            response = HttpResponse(conteudo, content_type='application/zip')
            response['Content-Disposition'] = f'attachment; filename="backup_{nome_arquivo}"'
            logger.info("Disciplina %s (%s) excluída por %s (concluída=%s)", disciplina.codigo, disciplina.pk,
                        request.user.pk, disciplina.concluida)
            disciplina.delete()
            response.set_cookie('download_backup_realizado', 'true', max_age=10)
            return response
    return render(request, 'academico/disciplinas/excluir_disciplina.html', {
        'disciplina': disciplina, 'form': form, 'erros_extra': erros_extra,
        'impacto': resumo_impacto_exclusao(disciplina)})


def _alterar_conclusao(request, pk, concluir):
    """Concluir (concluir=True) ou reabrir a disciplina, sempre com a senha do professor (check_password)."""
    from django.utils import timezone
    from ..forms import ConfirmarSenhaProfessorForm
    disciplina = disciplina_do_professor(request, pk)
    if disciplina.concluida == concluir:
        messages.info(request, f"A disciplina “{disciplina.nome}” já está {'concluída' if concluir else 'aberta para edição'}.")
        return redirect('detalhes_disciplina', pk=disciplina.uuid)
    form = ConfirmarSenhaProfessorForm(
        request.POST or None, usuario=request.user,
        erro_senha=("Senha incorreta. A disciplina não foi marcada como concluída." if concluir
                    else "Senha incorreta. A disciplina continua concluída."))
    if request.method == 'POST' and form.is_valid():
        disciplina.concluida = concluir
        disciplina.data_conclusao = timezone.now() if concluir else None
        disciplina.save(update_fields=['concluida', 'data_conclusao', 'data_atualizacao'])
        logger.info("Disciplina %s %s por %s", disciplina.codigo, 'concluída' if concluir else 'reaberta', request.user.pk)
        if concluir:
            messages.success(request, f"Disciplina “{disciplina.nome}” marcada como concluída. O conteúdo está protegido "
                                      "contra alterações; visualização, impressão e exportação continuam liberadas.")
        else:
            messages.success(request, f"Disciplina “{disciplina.nome}” reaberta. A edição está liberada novamente.")
        return redirect('detalhes_disciplina', pk=disciplina.uuid)
    return render(request, 'academico/disciplinas/confirmar_conclusao_disciplina.html', {
        'disciplina': disciplina, 'form': form, 'concluir': concluir})


@login_required
@user_passes_test(eh_professor_ou_staff)
def concluir_disciplina(request, pk):
    return _alterar_conclusao(request, pk, concluir=True)


@login_required
@user_passes_test(eh_professor_ou_staff)
def reabrir_disciplina(request, pk):
    return _alterar_conclusao(request, pk, concluir=False)

# --- Importação/Exportação ---

@login_required
@user_passes_test(eh_professor)
def importar_disciplina(request):
    """Importa o pacote .zip de "Exportar Disciplina" como uma nova disciplina do professor logado.
    Arquivos .json de versões anteriores (inclusive backups antigos de exclusão) continuam aceitos."""
    from ..exportacao import ErroImportacao, importar_disciplina_de_arquivo

    areas = AreaConhecimento.objects.filter(professor=request.user)
    if request.method == 'POST':
        arquivo = request.FILES.get('arquivo')
        area_id = request.POST.get('area_conhecimento')
        if not arquivo:
            messages.error(request, "Nenhum arquivo enviado.")
            return redirect('importar_disciplina')

        area = None
        if area_id:
            area = areas.filter(pk=area_id).first() if str(area_id).isdigit() else None
            if area is None:  # só áreas do próprio professor
                messages.error(request, "Área de conhecimento inválida.")
                return redirect('importar_disciplina')

        try:
            disciplina, resumo = importar_disciplina_de_arquivo(arquivo, request.user, area)
        except ErroImportacao as e:
            messages.error(request, str(e))
            return redirect('importar_disciplina')
        except Exception:
            logger.exception("Erro ao importar disciplina")
            messages.error(request, "Não foi possível importar o arquivo. Verifique se ele foi exportado por este sistema.")
            return redirect('importar_disciplina')

        partes = [f"{resumo['aulas']} aula{'s' if resumo['aulas'] != 1 else ''}"]
        if resumo['imagens']:
            partes.append(f"{resumo['imagens']} imagen{'s' if resumo['imagens'] != 1 else ''}")
        if resumo['recursos']:
            partes.append(f"{resumo['recursos']} recurso{'s' if resumo['recursos'] != 1 else ''}")
        messages.success(request, f"Disciplina “{disciplina.nome}” importada: {', '.join(partes)}.")
        return redirect('detalhes_disciplina', pk=disciplina.uuid)

    return render(request, 'academico/disciplinas/importar_disciplina.html', {'areas': areas})

@login_required
@user_passes_test(eh_professor)
def progresso_aluno_individual(request, turma_id, aluno_id):
    from academico.models import Turma, Aluno, Aula, AulaLida, Disciplina
    from registro_notas.views import boletins_para_professor

    turma = get_object_or_404(Turma, pk=turma_id, professor=request.user)
    aluno = get_object_or_404(Aluno, pk=aluno_id, turmas=turma)
    
    disciplinas = turma.disciplinas.all()
    aulas = Aula.objects.filter(disciplina__in=disciplinas, publicado=True)
    total_aulas = aulas.count()
    
    # Busca quais dessas aulas o aluno já marcou como lidas
    aulas_lidas_ids = AulaLida.objects.filter(
        aluno=aluno, 
        aula__in=aulas
    ).values_list('aula_id', flat=True)
    
    progresso_por_disciplina = []
    for disc in disciplinas:
        aulas_disc = aulas.filter(disciplina=disc)
        total = aulas_disc.count()
        lidas = aulas_disc.filter(pk__in=aulas_lidas_ids).count()
        porcentagem = (lidas / total * 100) if total > 0 else 0
        
        progresso_por_disciplina.append({
            'disciplina': disc,
            'total': total,
            'lidas': lidas,
            'porcentagem': round(porcentagem, 1)
        })

    return render(request, 'academico/progresso_alunos.html', {
        'aluno': aluno,
        'turma': turma,
        'progresso_por_disciplina': progresso_por_disciplina,
        # Adicione isto para corrigir o erro:
        'disciplina': disciplinas.first() if disciplinas.exists() else None,
        'boletins': boletins_para_professor(request.user, aluno, turma=turma),
    })


# --- Quadro de Avisos
@login_required
def listar_avisos(request, pk):
    turma = get_object_or_404(Turma, pk=pk)
    
    # 1. Defina as permissões primeiro
    e_autor = (request.user == turma.professor or request.user.is_staff)
    e_aluno = Aluno.objects.filter(user=request.user, turmas=turma).exists()
    
    if not e_autor and not e_aluno:
        raise PermissionDenied()

    # 2. Busque os dados
    avisos = Aviso.objects.filter(turma=turma).order_by('-fixado', '-data_criacao')
    eventos = Evento.objects.filter(turma=turma).order_by('data')
    
    # 3. Retorne tudo no contexto
    return render(request, 'academico/avisos.html', {
        'turma': turma,
        'avisos': avisos,
        'eventos': eventos, # Certifique-se que isso está aqui
        'e_autor': e_autor  # A variável que o template está cobrando
    })


@login_required
def criar_aviso(request, turma_pk):
    turma = get_object_or_404(Turma, pk=turma_pk)
    
    # Validação: Só o professor daquela turma (ou staff) pode criar
    e_autor = (request.user == turma.professor or request.user.is_staff)
    
    if not e_autor:
        raise PermissionDenied("Apenas o professor desta turma pode criar avisos.")
    
    if request.method == 'POST':
        Aviso.objects.create(
            turma=turma,
            titulo=request.POST.get('titulo'),
            conteudo=request.POST.get('conteudo'),
            prioridade=request.POST.get('prioridade'),
            fixado=(request.POST.get('fixado') == 'on')
        )
        return redirect('listar_avisos', pk=turma.pk)
        
    return render(request, 'academico/form_aviso.html', {'turma': turma})

@login_required
@user_passes_test(eh_professor)
def editar_aviso(request, pk):
    aviso = get_object_or_404(Aviso, pk=pk, turma__professor=request.user)
    turma = aviso.turma
    
    if request.method == 'POST':
        # Atualiza os dados
        aviso.titulo = request.POST.get('titulo')
        aviso.conteudo = request.POST.get('conteudo')
        aviso.prioridade = request.POST.get('prioridade')
        aviso.fixado = (request.POST.get('fixado') == 'on')
        aviso.save()
        return redirect('listar_avisos', pk=turma.pk)
        
    return render(request, 'academico/form_aviso.html', {'aviso': aviso, 'turma': turma})

@login_required
def excluir_aviso(request, pk):
    # 1. Busca o aviso
    aviso = get_object_or_404(Aviso, pk=pk)
    turma = aviso.turma
    
    # 2. Validação de permissão (apenas o professor da turma pode excluir)
    # Ajuste 'eh_professor' para a sua função de permissão real
    e_autor = (request.user == turma.professor or request.user.is_staff)
    
    if not e_autor:
        raise PermissionDenied("Você não tem permissão para excluir este aviso.")
    
    # 3. Processa a exclusão
    if request.method == 'POST':
        aviso.delete()
        return redirect('listar_avisos', pk=turma.pk)
    
    # 4. Renderiza uma página de confirmação (opcional, mas recomendado)
    return render(request, 'academico/confirmar_exclusao_aviso.html', {'aviso': aviso})

# Eventos (são mostrados no template de avisos - são as datas programadas para atividades e provas)
@login_required
@user_passes_test(eh_professor)
def criar_evento(request, turma_pk):
    turma = get_object_or_404(Turma, pk=turma_pk, professor=request.user)
    if request.method == 'POST':
        form = EventoForm(request.POST)
        if form.is_valid():
            evento = form.save(commit=False)
            evento.turma = turma
            evento.save()
            return redirect('listar_avisos', pk=turma.pk)
    else:
        form = EventoForm()
    return render(request, 'academico/form_evento.html', {'form': form, 'turma': turma})

@login_required
@user_passes_test(eh_professor)
def editar_evento(request, pk):
    evento = get_object_or_404(Evento, pk=pk, turma__professor=request.user)
    turma = evento.turma
    if request.method == 'POST':
        form = EventoForm(request.POST, instance=evento)
        if form.is_valid():
            form.save()
            return redirect('listar_avisos', pk=turma.pk)
    else:
        form = EventoForm(instance=evento)
    return render(request, 'academico/form_evento.html', {'form': form, 'turma': turma, 'evento': evento})

@login_required
@user_passes_test(eh_professor)
def excluir_evento(request, pk):
    evento = get_object_or_404(Evento, pk=pk, turma__professor=request.user)
    turma = evento.turma
    if request.method == 'POST':
        evento.delete()
        return redirect('listar_avisos', pk=turma.pk)
    return render(request, 'academico/confirmar_exclusao_evento.html', {'evento': evento, 'turma': turma})


# --- Exportação (ZIP com imagens) e apostila para impressão ---
@login_required
@user_passes_test(eh_professor_ou_staff)
def exportar_disciplina_zip(request, disciplina_pk):
    """Pacote ZIP da disciplina: apostila.html, aulas em Markdown, imagens e disciplina.json."""
    from ..exportacao import gerar_zip_disciplina

    disciplina = disciplina_do_professor(request, disciplina_pk)  # 404 para quem não é dono/staff
    try:
        conteudo, nome_arquivo = gerar_zip_disciplina(disciplina)
    except Exception:
        logger.exception("Falha ao exportar a disciplina %s", disciplina.pk)
        messages.error(request, "Não foi possível gerar o pacote da disciplina. Tente novamente.")
        return redirect('detalhes_disciplina', pk=disciplina.uuid)

    response = HttpResponse(conteudo, content_type='application/zip')
    response['Content-Disposition'] = f'attachment; filename="{nome_arquivo}"'
    return response


@login_required
@user_passes_test(eh_professor_ou_staff)
def apostila_disciplina(request, disciplina_pk):
    """Disciplina inteira em formato de apostila (capa, sumário e aulas) pronta para imprimir."""
    from ..exportacao import aulas_da_apostila, contexto_apostila, modo_de_impressao

    disciplina = disciplina_do_professor(request, disciplina_pk)
    incluir_rascunhos = request.GET.get('rascunhos') == '1'
    aulas = aulas_da_apostila(disciplina, incluir_rascunhos)
    contexto = contexto_apostila(disciplina, aulas)
    contexto.update({
        'incluir_rascunhos': incluir_rascunhos,
        'total_rascunhos': disciplina.aulas.filter(publicado=False).count(),
        'modo': modo_de_impressao(request),
        **impressao_visual.opcoes(request, disciplina),
    })
    return render(request, 'academico/impressao/apostila.html', contexto)


@login_required
@user_passes_test(eh_professor_ou_staff)
def caderno_questoes_disciplina(request, disciplina_pk):
    """Caderno de questões da disciplina (capa, sumário por capítulo, questões e gabarito)."""
    from django.utils import timezone
    from questoes.caderno import montar_caderno
    from ..exportacao import metadados_disciplina, modo_de_impressao, numerar_capitulos

    disciplina = disciplina_do_professor(request, disciplina_pk)
    aulas = numerar_capitulos(disciplina, disciplina.aulas.order_by('ordem'))
    capitulos, total = montar_caderno(disciplina, aulas)
    com_gabarito = request.GET.get('gabarito') != '0'
    return render(request, 'academico/impressao/caderno_questoes.html', {
        'disciplina': disciplina,
        'capitulos': capitulos,
        'total_questoes': total,
        'com_gabarito': com_gabarito,
        'tem_comentarios': any(q.gabarito for c in capitulos for q in c.itens),
        'gerada_em': timezone.localtime(),
        'modo': modo_de_impressao(request),
        **metadados_disciplina(disciplina),
        **impressao_visual.opcoes(request, disciplina),
    })


@login_required
@user_passes_test(eh_professor_ou_staff)
def central_impressao(request, disciplina_pk):
    """Central de Impressão: padrão visual, detalhes da capa e opções da apostila e do caderno.
    O formulário é GET e abre a apostila ou o caderno (nova aba) com as escolhas na URL."""
    from questoes.caderno import montar_caderno
    from ..exportacao import numerar_capitulos

    disciplina = disciplina_do_professor(request, disciplina_pk)
    aulas = list(disciplina.aulas.order_by('ordem'))
    _, total_questoes = montar_caderno(disciplina, numerar_capitulos(disciplina, aulas))
    return render(request, 'academico/disciplinas/central_impressao.html', {
        'disciplina': disciplina,
        'estilos': impressao_visual.ESTILOS,
        'estilo_padrao': impressao_visual.ESTILO_PADRAO,
        'paleta': impressao_visual.paleta(disciplina),
        'icone_capa': impressao_visual.icone_svg(disciplina.icone),
        'instituicoes': impressao_visual.instituicoes_disponiveis(disciplina),
        'turmas': impressao_visual.turmas_da_disciplina(disciplina),
        'total_publicadas': sum(1 for a in aulas if a.publicado),
        'total_rascunhos': sum(1 for a in aulas if not a.publicado),
        'total_questoes': total_questoes,
    })
