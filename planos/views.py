# Path: planos/views.py
"""Telas dos Planos de Aula (professor) e a página pública do link compartilhado."""
import calendar
import datetime
import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from academico.models import Disciplina, Turma
from academico.permissoes import eh_professor_ou_staff

from . import assistente, exportar, servicos
from .forms import (ANOS_SERIES, AssistenteForm, DiaSemAulaForm, EtapaFormSet, HabilidadeForm, HorarioForm,
                    ImportarBNCCForm, ObservacoesForm, PeriodoForm, PlanoForm, RecursoFormSet)
from .models import (DIAS_CURTOS, DIAS_SEMANA, DiaSemAula, EtapaPlano, HabilidadeBNCC, HorarioAula, Periodo,
                     PlanoAula, RecursoPlano)

so_professor = user_passes_test(eh_professor_ou_staff)
MESES = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro',
         'novembro', 'dezembro']


def _planos(user):
    return (PlanoAula.objects.filter(professor=user)
            .select_related('disciplina', 'turma', 'turma__instituicao'))


def _plano(request, pk):
    return get_object_or_404(_planos(request.user).prefetch_related('habilidades', 'etapas', 'recursos'), pk=pk)


def _voltar(request, padrao):
    destino = request.POST.get('voltar') or request.GET.get('voltar') or ''
    return destino if destino.startswith('/') and not destino.startswith('//') else padrao


def _por_uuid(qs, valor):
    """Registro pelo UUID público (None se vazio, inválido ou de outro professor)."""
    try:
        return qs.filter(uuid=valor).first() if valor else None
    except (ValueError, ValidationError):
        return None


def _id(request):
    """Id numérico vindo do POST (ou -1, que não casa com nada)."""
    valor = request.POST.get('id') or ''
    return int(valor) if valor.isdigit() else -1


def _data(valor, padrao=None):
    try:
        return datetime.date.fromisoformat(str(valor))
    except (TypeError, ValueError):
        return padrao


def _contexto_base(**extra):
    extra.setdefault('anos_series', ANOS_SERIES)
    return extra


# ------------------------------------------------------------------ como usar (instruções + base legal)
@login_required
@so_professor
def ajuda(request):
    return render(request, 'planos/ajuda.html')


# ------------------------------------------------------------------ início (fluxo de 4 passos)
@login_required
@so_professor
def inicio(request):
    hoje = servicos.hoje()
    semana = servicos.inicio_semana(hoje)
    planos = _planos(request.user)
    da_semana = list(planos.filter(data__range=(semana, semana + datetime.timedelta(days=6)))
                     .prefetch_related('etapas').order_by('data', 'horario'))
    proximos = list(planos.filter(data__gt=semana + datetime.timedelta(days=6)).order_by('data', 'horario')[:6])
    sem_data = planos.filter(data__isnull=True).count()
    n_horarios = HorarioAula.objects.filter(professor=request.user).count()
    n_turmas = Turma.objects.filter(professor=request.user).count()
    return render(request, 'planos/inicio.html', _contexto_base(
        da_semana=da_semana, proximos=proximos, sem_data=sem_data, n_horarios=n_horarios, n_turmas=n_turmas,
        total=planos.count(), concluidos=planos.filter(situacao='CONCLUIDO').count(),
        atrasados=planos.filter(data__lt=hoje).exclude(situacao='CONCLUIDO').count(), hoje=hoje,
        periodos=Periodo.objects.filter(professor=request.user).select_related('disciplina', 'turma')
        .annotate(n=Count('planos'))[:5]))


# ------------------------------------------------------------------ passo 1: dias e horários
@login_required
@so_professor
def configurar(request):
    form = HorarioForm(user=request.user)
    folga = DiaSemAulaForm(user=request.user, initial={'data': request.GET.get('data') or None})
    if request.method == 'POST':
        acao = request.POST.get('acao')
        if acao == 'horario':
            form = HorarioForm(request.POST, user=request.user)
            if form.is_valid():
                h = form.save(commit=False)
                h.professor = request.user
                if HorarioAula.objects.filter(turma=h.turma, disciplina=h.disciplina, dia_semana=h.dia_semana,
                                              hora_inicio=h.hora_inicio).exists():
                    messages.warning(request, 'Este horário já está cadastrado.')
                else:
                    h.save()
                    messages.success(request, f'Horário adicionado: {h.turma.nome} · {h.disciplina.nome} · {h}.')
                return redirect('planos:configurar')
        elif acao == 'remover_horario':
            HorarioAula.objects.filter(professor=request.user, pk=_id(request)).delete()
            messages.success(request, 'Horário removido.')
            return redirect('planos:configurar')
        elif acao == 'folga':
            folga = DiaSemAulaForm(request.POST, user=request.user)
            if folga.is_valid():
                dia = folga.save(commit=False)
                dia.professor = request.user
                dia.save()
                texto = f'Dia sem aula registrado: {dia.data:%d/%m/%Y}.'
                if folga.cleaned_data.get('empurrar'):
                    n = servicos.empurrar(request.user, dia.data, dia.turma)
                    texto += f' {n} aula(s) passaram para a próxima data de aula.' if n else ' Não havia aulas planejadas a mover.'
                messages.success(request, texto)
                return redirect(_voltar(request, reverse('planos:configurar')))
        elif acao == 'remover_folga':
            DiaSemAula.objects.filter(professor=request.user, pk=_id(request)).delete()
            messages.success(request, 'Dia sem aula removido (as aulas já movidas continuam nas novas datas).')
            return redirect('planos:configurar')
    turmas = (Turma.objects.filter(professor=request.user).select_related('instituicao').prefetch_related(
        'disciplinas', Prefetch('horarios_aula', queryset=HorarioAula.objects.select_related('disciplina'))).order_by('-ano', 'nome'))
    return render(request, 'planos/configurar.html', _contexto_base(
        form=form, folga=folga, turmas=turmas, dias=DIAS_SEMANA,
        folgas=DiaSemAula.objects.filter(professor=request.user, data__gte=servicos.hoje() - datetime.timedelta(days=30))
        .select_related('turma')))


# ------------------------------------------------------------------ passo 2: período
@login_required
@so_professor
def periodo(request):
    inicial = {'inicio': servicos.inicio_semana(servicos.hoje()) + datetime.timedelta(days=7)
               if servicos.hoje().weekday() >= 4 else servicos.hoje(), 'tipo': request.GET.get('tipo', 'SEMANA')}
    form = PeriodoForm(request.POST or None, user=request.user, initial=inicial)
    previa = None
    if request.method == 'POST' and form.is_valid():
        d = form.cleaned_data
        if request.POST.get('acao') == 'previa':
            previa = [dia for dia, _ in servicos.dias_de_aula(request.user, d['turma'], d['disciplina'], d['inicio'],
                                                               d['fim'], d['dias_semana'])] if d['tipo'] != 'AULA' else [d['inicio']]
        else:
            per, planos = servicos.criar_periodo(
                request.user, d['disciplina'], d['turma'], d['tipo'], d['inicio'], d['fim'], d['tema'],
                temas=re.split(r'\r?\n', d.get('temas') or ''), dias_semana=d['dias_semana'],
                habilidades=list(d['habilidades']), metodologia=d['metodologia'], ano_serie=d['ano_serie'])
            if not planos:
                messages.error(request, 'Não há dias de aula nesse intervalo. Cadastre os horários da turma (passo 1) '
                                        'ou marque os dias de aula.')
            else:
                messages.success(request, f'{len(planos)} plano(s) criado(s) com rascunho. Ajuste cada aula no calendário.')
                if len(planos) == 1:
                    return redirect('planos:editar', pk=planos[0].uuid)
                return redirect(f"{reverse('planos:calendario')}?modo=lista&data={per.inicio.isoformat()}")
    tem_horarios = HorarioAula.objects.filter(professor=request.user).exists()
    escolhidas = list(HabilidadeBNCC.visiveis(request.user).filter(
        pk__in=[i for i in request.POST.getlist('habilidades') if i.isdigit()])) if form.is_bound else []
    return render(request, 'planos/periodo.html', _contexto_base(form=form, previa=previa, tem_horarios=tem_horarios,
                                                                 dias_curtos=DIAS_CURTOS, escolhidas=escolhidas))


# ------------------------------------------------------------------ passo 3: criação assistida
@login_required
@so_professor
def novo(request):
    inicial = {'data': _data(request.GET.get('data')), 'duracao_min': 50, 'quantidade_aulas': 1}
    inicial['disciplina'] = _por_uuid(Disciplina.objects.filter(professor=request.user), request.GET.get('disciplina'))
    inicial['turma'] = _por_uuid(Turma.objects.filter(professor=request.user), request.GET.get('turma'))
    form = AssistenteForm(request.POST or None, request.FILES or None, user=request.user, initial=inicial)
    gerado_prompt = None
    if request.method == 'POST' and form.is_valid():
        d = form.cleaned_data
        acao = request.POST.get('acao', 'local')
        habilidades = list(d['habilidades'])
        total = d['duracao_min'] * d['quantidade_aulas']
        if acao == 'prompt':
            gerado_prompt = assistente.prompt(d['tema'], total, d['metodologia'], habilidades, d['ano_serie'],
                                              d['disciplina'].nome, d['apoio'])
        else:
            if acao == 'importar':
                try:
                    rascunho = assistente.ler_resposta(request.POST.get('resposta_ia', ''))
                except ValueError as erro:
                    form.add_error(None, f'Resposta da IA: {erro}')
                    rascunho = None
            elif acao == 'vazio':
                rascunho = {}
            else:
                rascunho = assistente.gerar_local(d['tema'], total, d['metodologia'], habilidades, d['ano_serie'], d['apoio'])
            if rascunho is not None:
                with transaction.atomic():
                    plano = PlanoAula.objects.create(
                        professor=request.user, disciplina=d['disciplina'], turma=d['turma'], titulo=d['tema'],
                        ano_serie=d['ano_serie'], data=d['data'], duracao_min=d['duracao_min'],
                        quantidade_aulas=d['quantidade_aulas'], metodologia=d['metodologia'],
                        situacao='RASCUNHO' if acao == 'vazio' else 'PLANEJADO')
                    plano.habilidades.set(habilidades)
                    if rascunho:
                        assistente.aplicar(plano, rascunho)
                origem = {'local': 'Rascunho gerado pelo assistente.', 'importar': 'Plano preenchido com a resposta da IA.',
                          'vazio': 'Plano criado em branco.'}[acao if acao in ('local', 'importar', 'vazio') else 'local']
                messages.success(request, origem + ' Ajuste o que quiser e salve.')
                return redirect('planos:editar', pk=plano.uuid)
    escolhidas = []
    if form.is_bound:
        ids = [i for i in request.POST.getlist('habilidades') if i.isdigit()]
        escolhidas = list(HabilidadeBNCC.visiveis(request.user).filter(pk__in=ids))
    return render(request, 'planos/novo.html', _contexto_base(form=form, prompt=gerado_prompt, escolhidas=escolhidas,
                                                              metodologias=assistente.METODOLOGIAS))


# ------------------------------------------------------------------ passo 4: edição e execução
@login_required
@so_professor
def editar(request, pk):
    plano = _plano(request, pk)
    form = PlanoForm(request.POST or None, instance=plano, user=request.user)
    etapas = EtapaFormSet(request.POST or None, instance=plano, prefix='etapas')
    recursos = RecursoFormSet(request.POST or None, instance=plano, prefix='recursos')
    if request.method == 'POST':
        if form.is_valid() and etapas.is_valid() and recursos.is_valid():
            with transaction.atomic():
                plano = form.save(commit=False)
                if plano.situacao == 'CONCLUIDO' and not plano.concluido_em:
                    plano.concluido_em = timezone.now()
                elif plano.situacao != 'CONCLUIDO':
                    plano.concluido_em = None
                plano.save()
                form.save_m2m()
                etapas.save()
                recursos.save()
            messages.success(request, 'Plano salvo.')
            if request.POST.get('depois') == 'ver':
                return redirect('planos:ver', pk=plano.uuid)
            return redirect('planos:editar', pk=plano.uuid)
        messages.error(request, 'Confira os campos destacados.')
    escolhidas = list(plano.habilidades.all()) if not form.is_bound else list(
        HabilidadeBNCC.visiveis(request.user).filter(pk__in=[i for i in request.POST.getlist('habilidades') if i.isdigit()]))
    return render(request, 'planos/editar.html', _contexto_base(
        plano=plano, form=form, etapas=etapas, recursos=recursos, escolhidas=escolhidas,
        tipos_etapa=EtapaPlano.TIPOS, metodologias=assistente.METODOLOGIAS))


@login_required
@so_professor
def ver(request, pk):
    plano = _plano(request, pk)
    turmas = Turma.objects.filter(professor=request.user, disciplinas=plano.disciplina).exclude(pk=plano.turma_id)
    proxima = None
    if plano.data and plano.turma_id:
        datas = servicos.proximas_datas(request.user, plano.turma, plano.disciplina, plano.data, 1)
        proxima = datas[0] if datas else None
    return render(request, 'planos/ver.html', {
        'plano': plano, 'ident': exportar.identificacao(plano), 'obs_form': ObservacoesForm(instance=plano),
        'feitas': sum(1 for e in plano.etapas.all() if e.concluida),
        'turmas_replicar': turmas, 'link': request.build_absolute_uri(reverse('planos:publico', args=[plano.token_link]))
        if plano.token_link else '', 'proxima': proxima})


@login_required
@so_professor
@require_POST
def concluir(request, pk):
    plano = _plano(request, pk)
    concluir_ = request.POST.get('concluido', '1') == '1'
    plano.situacao = 'CONCLUIDO' if concluir_ else 'PLANEJADO'
    plano.concluido_em = timezone.now() if concluir_ else None
    plano.save(update_fields=['situacao', 'concluido_em', 'atualizado_em'])
    if concluir_:
        plano.etapas.update(concluida=True)
    if _quer_json(request):
        return JsonResponse({'ok': True, 'concluido': concluir_})
    messages.success(request, 'Aula marcada como concluída. Registre as observações pós-aula.' if concluir_
                     else 'Aula reaberta.')
    return redirect(_voltar(request, reverse('planos:ver', args=[plano.uuid])))


@login_required
@so_professor
@require_POST
def concluir_etapa(request, pk, etapa_id):
    plano = _plano(request, pk)
    etapa = get_object_or_404(EtapaPlano, plano=plano, pk=etapa_id)
    etapa.concluida = request.POST.get('concluida', '1') == '1'
    etapa.save(update_fields=['concluida'])
    feitas = plano.etapas.filter(concluida=True).count()
    total = plano.etapas.count()
    if _quer_json(request):
        return JsonResponse({'ok': True, 'concluida': etapa.concluida, 'feitas': feitas, 'total': total})
    return redirect(_voltar(request, reverse('planos:ver', args=[plano.uuid])))


@login_required
@so_professor
@require_POST
def observacoes(request, pk):
    plano = _plano(request, pk)
    form = ObservacoesForm(request.POST, instance=plano)
    if form.is_valid():
        form.save()
        messages.success(request, 'Observações pós-aula salvas.')
    return redirect(reverse('planos:ver', args=[plano.uuid]) + '#pos-aula')


@login_required
@so_professor
@require_POST
def assistente_plano(request, pk):
    """Refaz o roteiro do plano com o assistente local ou com a resposta da IA externa."""
    plano = _plano(request, pk)
    acao = request.POST.get('acao', 'local')
    try:
        if acao == 'importar':
            rascunho = assistente.ler_resposta(request.POST.get('resposta_ia', ''))
        else:
            rascunho = assistente.gerar_local(plano.titulo, plano.minutos_total, plano.metodologia,
                                              list(plano.habilidades.all()), plano.ano_serie)
    except ValueError as erro:
        messages.error(request, f'Resposta da IA: {erro}')
        return redirect(reverse('planos:editar', args=[plano.uuid]) + '#assistente')
    assistente.aplicar(plano, rascunho, substituir_etapas=request.POST.get('substituir', '1') == '1')
    messages.success(request, 'Roteiro e sugestões atualizados pelo assistente.')
    return redirect('planos:editar', pk=plano.uuid)


@login_required
@so_professor
def prompt_plano(request, pk):
    plano = _plano(request, pk)
    texto = assistente.prompt(plano.titulo, plano.minutos_total, plano.metodologia, list(plano.habilidades.all()),
                              plano.ano_serie, plano.disciplina.nome)
    return JsonResponse({'prompt': texto})


@login_required
@so_professor
@require_POST
def mover(request, pk):
    """Reagenda o plano (data nova; vazio = tira do calendário)."""
    plano = _plano(request, pk)
    nova = _data(request.POST.get('data'))
    if request.POST.get('data') and not nova:
        return _erro(request, 'Data inválida.', plano)
    plano.data = nova
    plano.save(update_fields=['data', 'atualizado_em'])
    if _quer_json(request):
        return JsonResponse({'ok': True, 'data': nova.isoformat() if nova else ''})
    messages.success(request, f'Aula reagendada para {nova:%d/%m/%Y}.' if nova else 'Aula tirada do calendário (sem data).')
    return redirect(_voltar(request, reverse('planos:ver', args=[plano.uuid])))


@login_required
@so_professor
@require_POST
def duplicar(request, pk):
    """Duplicar (biblioteca, novo ano/semestre) ou replicar para outra turma, com data opcional."""
    plano = _plano(request, pk)
    turma = None
    if request.POST.get('turma'):
        turma = _por_uuid(Turma.objects.filter(professor=request.user), request.POST['turma'])
        if turma is None:
            raise Http404
        if not turma.disciplinas.filter(pk=plano.disciplina_id).exists():
            messages.error(request, f'A turma {turma.nome} não tem a disciplina {plano.disciplina.nome}.')
            return redirect('planos:ver', pk=plano.uuid)
    data = _data(request.POST.get('data'))
    if turma and not data and request.POST.get('proxima_aula'):
        datas = servicos.proximas_datas(request.user, turma, plano.disciplina, servicos.hoje() - datetime.timedelta(days=1), 1)
        data = datas[0] if datas else None
    novo = servicos.duplicar(plano, request.user, turma=turma, data=data, manter_turma=not request.POST.get('sem_turma'))
    destino = f' para {turma.nome}' if turma else ''
    messages.success(request, f'Plano copiado{destino}' + (f' em {data:%d/%m/%Y}.' if data else '.') + ' Esta é a cópia.')
    return redirect('planos:editar', pk=novo.uuid)


@login_required
@so_professor
def excluir(request, pk):
    plano = _plano(request, pk)
    if request.method == 'POST':
        titulo = plano.titulo
        plano.delete()
        messages.success(request, f'Plano "{titulo}" excluído.')
        return redirect('planos:inicio')
    return render(request, 'planos/excluir.html', {'plano': plano})


@login_required
@so_professor
@require_POST
def compartilhar(request, pk):
    plano = _plano(request, pk)
    if request.POST.get('acao') == 'revogar':
        plano.token_link = None
        plano.compartilhado_em = None
        messages.success(request, 'Link desativado: quem tinha o endereço não consegue mais abrir o plano.')
    else:
        plano.gerar_token_link()
        plano.compartilhado_em = timezone.now()
        messages.success(request, 'Link de compartilhamento criado. Quem tiver o link vê o plano (somente leitura).')
    plano.save(update_fields=['token_link', 'compartilhado_em', 'atualizado_em'])
    return redirect(reverse('planos:ver', args=[plano.uuid]) + '#compartilhar')


def publico(request, token):
    """Plano compartilhado por link (coordenação, professor substituto): somente leitura, sem login."""
    plano = get_object_or_404(PlanoAula.objects.select_related('disciplina', 'turma', 'professor')
                              .prefetch_related('habilidades', 'etapas', 'recursos'), token_link=token)
    return render(request, 'planos/imprimir.html', {'plano': plano, 'ident': exportar.identificacao(plano),
                                                    'publico': True})


@login_required
@so_professor
def imprimir(request, pk):
    plano = _plano(request, pk)
    return render(request, 'planos/imprimir.html', {'plano': plano, 'ident': exportar.identificacao(plano)})


@login_required
@so_professor
def word(request, pk):
    plano = _plano(request, pk)
    nome = slugify(plano.titulo)[:60] or 'plano-de-aula'
    resposta = HttpResponse(exportar.docx(plano),
                            content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
    resposta['Content-Disposition'] = f'attachment; filename="plano-{nome}.docx"'
    return resposta


# ------------------------------------------------------------------ calendário
@login_required
@so_professor
def calendario(request):
    modo = request.GET.get('modo', 'semana')
    if modo not in ('semana', 'mes', 'lista'):
        modo = 'semana'
    hoje = servicos.hoje()
    ref = _data(request.GET.get('data'), hoje)
    planos = _planos(request.user).prefetch_related('etapas')
    turma = disciplina = None
    turma = _por_uuid(Turma.objects.filter(professor=request.user), request.GET.get('turma'))
    disciplina = _por_uuid(Disciplina.objects.filter(professor=request.user), request.GET.get('disciplina'))
    if turma:
        planos = planos.filter(turma=turma)
    if disciplina:
        planos = planos.filter(disciplina=disciplina)

    if modo == 'semana':
        inicio = servicos.inicio_semana(ref)
        fim = inicio + datetime.timedelta(days=6)
        anterior, seguinte = inicio - datetime.timedelta(days=7), inicio + datetime.timedelta(days=7)
        titulo = f'{inicio:%d/%m} a {fim:%d/%m/%Y}'
    elif modo == 'mes':
        inicio = ref.replace(day=1)
        fim = inicio.replace(day=calendar.monthrange(inicio.year, inicio.month)[1])
        anterior = (inicio - datetime.timedelta(days=1)).replace(day=1)
        seguinte = fim + datetime.timedelta(days=1)
        titulo = f'{MESES[inicio.month - 1].capitalize()} de {inicio.year}'
    else:
        inicio = servicos.inicio_semana(ref)
        fim = inicio + datetime.timedelta(days=89)
        anterior, seguinte = inicio - datetime.timedelta(days=90), fim + datetime.timedelta(days=1)
        titulo = f'{inicio:%d/%m/%Y} a {fim:%d/%m/%Y}'

    grade_ini = servicos.inicio_semana(inicio) if modo == 'mes' else inicio
    grade_fim = (servicos.inicio_semana(fim) + datetime.timedelta(days=6)) if modo == 'mes' else fim
    no_periodo = list(planos.filter(data__range=(grade_ini, grade_fim)).order_by('data', 'horario', 'pk'))
    folgas = {}
    for f in DiaSemAula.objects.filter(professor=request.user, data__range=(grade_ini, grade_fim)).select_related('turma'):
        folgas.setdefault(f.data, []).append(f)
    por_dia = {}
    for p in no_periodo:
        por_dia.setdefault(p.data, []).append(p)

    dias, dia = [], grade_ini
    while dia <= grade_fim:
        if modo != 'lista' or por_dia.get(dia) or folgas.get(dia):
            dias.append({'data': dia, 'planos': por_dia.get(dia, []), 'folgas': folgas.get(dia, []), 'hoje': dia == hoje,
                         'fora': modo == 'mes' and dia.month != inicio.month, 'curto': DIAS_CURTOS[dia.weekday()]})
        dia += datetime.timedelta(days=1)
    semanas = [dias[i:i + 7] for i in range(0, len(dias), 7)] if modo == 'mes' else []
    filtros = '&'.join(f'{k}={request.GET[k]}' for k in ('turma', 'disciplina') if request.GET.get(k))
    return render(request, 'planos/calendario.html', {
        'modo': modo, 'dias': dias, 'semanas': semanas, 'titulo': titulo, 'ref': ref, 'hoje': hoje,
        'anterior': anterior, 'seguinte': seguinte, 'filtros': ('&' + filtros) if filtros else '',
        'turmas': Turma.objects.filter(professor=request.user).order_by('-ano', 'nome'),
        'disciplinas': Disciplina.objects.filter(professor=request.user).order_by('nome'),
        'turma': turma, 'disciplina': disciplina, 'dias_curtos': DIAS_CURTOS, 'folga': DiaSemAulaForm(user=request.user),
        'sem_data': planos.filter(data__isnull=True).count()})


# ------------------------------------------------------------------ biblioteca
@login_required
@so_professor
def biblioteca(request):
    aba = request.GET.get('aba', 'planos')
    q = (request.GET.get('q') or '').strip()
    disciplina = _por_uuid(Disciplina.objects.filter(professor=request.user), request.GET.get('disciplina'))
    planos = _planos(request.user)
    if disciplina:
        planos = planos.filter(disciplina=disciplina)
    contexto = {'aba': aba, 'q': q, 'disciplina': disciplina,
                'disciplinas': Disciplina.objects.filter(professor=request.user).order_by('nome'),
                'destinos': _planos(request.user).exclude(situacao='CONCLUIDO').order_by('-atualizado_em')[:40]}
    if aba == 'etapas':
        etapas = EtapaPlano.objects.filter(plano__in=planos).select_related('plano', 'plano__disciplina')
        if q:
            etapas = etapas.filter(Q(titulo__icontains=q) | Q(descricao__icontains=q) | Q(plano__titulo__icontains=q))
        if request.GET.get('tipo'):
            etapas = etapas.filter(tipo=request.GET['tipo'])
        contexto.update(itens=etapas.order_by('-plano__atualizado_em', 'ordem')[:120], tipos=EtapaPlano.TIPOS)
    elif aba == 'materiais':
        recursos = RecursoPlano.objects.filter(plano__in=planos).select_related('plano', 'plano__disciplina')
        if q:
            recursos = recursos.filter(Q(titulo__icontains=q) | Q(url__icontains=q) | Q(observacao__icontains=q))
        if request.GET.get('tipo'):
            recursos = recursos.filter(tipo=request.GET['tipo'])
        contexto.update(itens=recursos.order_by('-plano__atualizado_em', 'ordem')[:120], tipos=RecursoPlano.TIPOS)
    else:
        aba = contexto['aba'] = 'planos'
        if q:
            planos = planos.filter(Q(titulo__icontains=q) | Q(objetivos__icontains=q) | Q(habilidades__codigo__icontains=q)
                                   | Q(ano_serie__icontains=q)).distinct()
        if (request.GET.get('ano') or '').isdigit():
            planos = planos.filter(criado_em__year=request.GET['ano'])
        contexto.update(itens=planos.annotate(n_etapas=Count('etapas', distinct=True)).order_by('-atualizado_em')[:120],
                        anos=sorted({d.year for d in _planos(request.user).dates('criado_em', 'year')}, reverse=True),
                        turmas=Turma.objects.filter(professor=request.user).order_by('-ano', 'nome'))
    return render(request, 'planos/biblioteca.html', contexto)


@login_required
@so_professor
@require_POST
def reutilizar(request):
    """Biblioteca: copia uma etapa ou um material para outro plano."""
    destino = _por_uuid(_planos(request.user), request.POST.get('destino'))
    if destino is None:
        raise Http404
    if (request.POST.get('etapa') or '').isdigit():
        etapa = get_object_or_404(EtapaPlano, pk=request.POST['etapa'], plano__professor=request.user)
        servicos.copiar_etapa(etapa, destino)
        messages.success(request, f'Etapa "{etapa.titulo}" adicionada ao plano "{destino.titulo}".')
    elif (request.POST.get('recurso') or '').isdigit():
        recurso = get_object_or_404(RecursoPlano, pk=request.POST['recurso'], plano__professor=request.user)
        servicos.copiar_recurso(recurso, destino)
        messages.success(request, f'Material "{recurso.titulo}" adicionado ao plano "{destino.titulo}".')
    return redirect('planos:editar', pk=destino.uuid)


# ------------------------------------------------------------------ BNCC
# "EF06MA01 ; texto", "(EM13MAT101) texto", "EF06MA01 - texto", "CG05: texto"
LINHA_BNCC = re.compile(r'^\s*\(?([A-Za-z]{2}\d{2}[A-Za-z]{2,4}\d{2,3}|[A-Za-z]{2,4}\d{1,3})\)?\s*[;:,|\t\-–—]*\s*(.*)$')


@login_required
@so_professor
def bncc(request):
    q = (request.GET.get('q') or '').strip()
    itens = HabilidadeBNCC.visiveis(request.user)
    if q:
        itens = itens.filter(Q(codigo__icontains=q) | Q(descricao__icontains=q) | Q(componente__icontains=q))
    if request.GET.get('etapa'):
        itens = itens.filter(etapa=request.GET['etapa'])
    if request.GET.get('tipo'):
        itens = itens.filter(tipo=request.GET['tipo'])
    editar_obj = None
    if (request.GET.get('editar') or '').isdigit():
        editar_obj = HabilidadeBNCC.visiveis(request.user).filter(pk=request.GET['editar']).first()
    form = HabilidadeForm(instance=editar_obj if editar_obj and editar_obj.professor_id else None, user=request.user,
                          initial={'codigo': editar_obj.codigo, 'tipo': editar_obj.tipo, 'etapa': editar_obj.etapa,
                                   'componente': editar_obj.componente, 'anos': editar_obj.anos,
                                   'descricao': editar_obj.descricao} if editar_obj and not editar_obj.professor_id else None)
    importar = ImportarBNCCForm()
    if request.method == 'POST':
        acao = request.POST.get('acao')
        if acao == 'salvar':
            ident = request.POST.get('id') or ''
            instancia = HabilidadeBNCC.objects.filter(professor=request.user, pk=ident).first() if ident.isdigit() else None
            form = HabilidadeForm(request.POST, instance=instancia, user=request.user)
            if form.is_valid():
                h = form.save(commit=False)
                h.professor = request.user
                h.save()
                messages.success(request, f'{h.codigo} salvo na sua lista.')
                return redirect(f"{reverse('planos:bncc')}?q={h.codigo}")
        elif acao == 'importar':
            importar = ImportarBNCCForm(request.POST)
            if importar.is_valid():
                novos = atualizados = ignorados = 0
                for linha in importar.cleaned_data['texto'].splitlines()[:2000]:
                    m = LINHA_BNCC.match(linha)
                    texto = m.group(2).strip(' ;:-–—|\t')[:2000] if m else ''
                    if not texto:
                        ignorados += bool(linha.strip())
                        continue
                    codigo = m.group(1).upper()
                    etapa = codigo[:2] if codigo[:2] in ('EI', 'EF', 'EM') else ''
                    _, criado = HabilidadeBNCC.objects.update_or_create(
                        professor=request.user, codigo=codigo, defaults={'descricao': texto, 'etapa': etapa, 'tipo': 'HABILIDADE'})
                    novos += criado
                    atualizados += not criado
                messages.success(request, f'Importação: {novos} novo(s), {atualizados} atualizado(s)'
                                          + (f', {ignorados} linha(s) sem código reconhecido.' if ignorados else '.'))
                return redirect('planos:bncc')
        elif acao == 'remover':
            HabilidadeBNCC.objects.filter(professor=request.user, pk=_id(request)).delete()
            messages.success(request, 'Código removido da sua lista (planos que o usavam ficam sem ele).')
            return redirect('planos:bncc')
    return render(request, 'planos/bncc.html', {
        'itens': itens.order_by('tipo', 'codigo')[:300], 'q': q, 'form': form, 'importar': importar,
        'editar_obj': editar_obj, 'etapas': HabilidadeBNCC.ETAPAS, 'tipos': HabilidadeBNCC.TIPOS,
        'total': HabilidadeBNCC.visiveis(request.user).count()})


@login_required
@so_professor
def bncc_buscar(request):
    """JSON para o seletor de habilidades (código ou palavra-chave)."""
    q = (request.GET.get('q') or '').strip()
    itens = HabilidadeBNCC.visiveis(request.user)
    if q:
        termos = q.split()
        for t in termos[:5]:
            itens = itens.filter(Q(codigo__icontains=t) | Q(descricao__icontains=t) | Q(componente__icontains=t))
    if request.GET.get('etapa'):
        itens = itens.filter(etapa=request.GET['etapa'])
    return JsonResponse({'itens': [
        {'id': h.pk, 'codigo': h.codigo, 'descricao': h.descricao, 'tipo': h.get_tipo_display(), 'componente': h.componente,
         'proprio': bool(h.professor_id)} for h in itens.order_by('tipo', 'codigo')[:30]]})


def _quer_json(request):
    return 'application/json' in request.headers.get('accept', '') or request.headers.get('x-requested-with') == 'XMLHttpRequest'


def _erro(request, texto, plano):
    if _quer_json(request):
        return JsonResponse({'ok': False, 'erro': texto}, status=400)
    messages.error(request, texto)
    return redirect('planos:ver', pk=plano.uuid)
