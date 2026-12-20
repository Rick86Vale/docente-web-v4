# Path: registro_notas/views.py
"""Telas do Registro de Notas: painel e diário do professor; boletim individual do aluno."""
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from academico.alunos_turma import ErroInclusao, incluir_aluno
from academico.forms import AdicionarAlunoTurmaForm
from academico.models import Aluno, Disciplina, Turma
from academico.permissoes import eh_professor_ou_staff

from .calculo import calcular
from .forms import AtividadeForm, ConfigurarRegistroForm
from .models import Atividade, Nota, Periodo, RegistroNotas
from .sincronizacao import sincronizar


def _eh_aluno(user):
    return user.is_authenticated and getattr(user, 'tipo_usuario', None) == 'ALUNO'


def _registro_do_professor(request, pk):
    registro = get_object_or_404(RegistroNotas.objects.select_related('disciplina', 'turma', 'turma__instituicao'), pk=pk)
    if not (request.user.is_staff or registro.professor_id == request.user.pk):
        raise Http404
    return registro


def _alunos(registro):
    return list(Aluno.objects.filter(turmas=registro.turma).select_related('user')
                .order_by('user__first_name', 'user__last_name', 'user__username'))


def _url_registro(registro, aba=None):
    url = reverse('registro_notas:registro', args=[registro.uuid])
    return f"{url}?p={aba}" if aba else url


# ---------------------------------------------------------------- professor
@login_required
@user_passes_test(eh_professor_ou_staff)
def painel(request):
    """Lista dos registros do professor + criação (escolhe turma · disciplina)."""
    registros = list(RegistroNotas.objects.filter(professor=request.user)
                     .select_related('disciplina', 'turma', 'turma__instituicao').prefetch_related('periodos'))
    existentes = {(r.turma_id, r.disciplina_id) for r in registros}
    combinacoes = []
    for t in (Turma.objects.filter(professor=request.user).select_related('instituicao')
              .prefetch_related('disciplinas').order_by('-ano', 'nome')):
        for d in t.disciplinas.all():
            if d.professor_id == request.user.pk and (t.pk, d.pk) not in existentes:
                combinacoes.append((f"{t.uuid}|{d.uuid}", f"{d.nome} · {t.nome}" + (f" ({t.instituicao.nome})" if t.instituicao_id else "")))

    if request.method == 'POST':
        try:
            t_uuid, d_uuid = request.POST.get('combinacao', '').split('|')
            turma = Turma.objects.get(uuid=t_uuid, professor=request.user)
            disciplina = Disciplina.objects.get(uuid=d_uuid, professor=request.user, turmas=turma)
        except (ValueError, Turma.DoesNotExist, Disciplina.DoesNotExist):
            messages.error(request, "Escolha uma turma e disciplina da lista.")
            return redirect('registro_notas:painel')
        regime = request.POST.get('regime')
        if regime not in dict(RegistroNotas.REGIMES):
            regime = RegistroNotas.BIMESTRAL
        try:
            quantidade = int(request.POST.get('quantidade') or RegistroNotas.QUANTIDADE_SUGERIDA[regime])
        except ValueError:
            quantidade = RegistroNotas.QUANTIDADE_SUGERIDA[regime]
        with transaction.atomic():
            registro, criado = RegistroNotas.objects.get_or_create(
                disciplina=disciplina, turma=turma, defaults={'professor': request.user, 'regime': regime})
            if criado:
                registro.ajustar_periodos(quantidade)
        if criado:
            messages.success(request, f"Registro de notas criado: {disciplina.nome} · {turma.nome}.")
        return redirect(_url_registro(registro))

    for r in registros:
        r.total_periodos = len(r.periodos.all())
        r.total_alunos = r.turma.alunos_na_turma.count()
        r.total_atividades = r.atividades.count()
    return render(request, 'registro_notas/painel.html', {
        'registros': registros, 'combinacoes': combinacoes,
        'regimes': RegistroNotas.REGIMES, 'sugestao': RegistroNotas.QUANTIDADE_SUGERIDA,
    })


@login_required
@user_passes_test(eh_professor_ou_staff)
def registro(request, pk):
    """Diário: uma aba por período (lançar notas) + aba "Geral" (médias consolidadas)."""
    registro = _registro_do_professor(request, pk)
    if not registro.periodos.exists():
        registro.ajustar_periodos(RegistroNotas.QUANTIDADE_SUGERIDA[registro.regime])
    info = sincronizar(registro)
    alunos = _alunos(registro)
    boletim = calcular(registro, alunos, info)

    aba = request.GET.get('p') or request.POST.get('p')
    if aba != 'geral':
        ordens = [b['periodo'].ordem for b in boletim['periodos']]
        try:
            aba = int(aba)
        except (TypeError, ValueError):
            aba = registro.periodo_atual.ordem if registro.periodo_atual_id else ordens[0]
        if aba not in ordens:
            aba = ordens[0]
    atual = None if aba == 'geral' else next(b for b in boletim['periodos'] if b['periodo'].ordem == aba)

    if request.method == 'POST' and atual is not None:
        if atual['periodo'].enviado:
            messages.error(request, f"As notas de {atual['periodo'].nome} já foram enviadas. Para mudar alguma, "
                                    "use \"Ajuste de notas\" (pede a sua senha).")
            return redirect(_url_registro(registro, aba))
        salvas, erros = _salvar_notas(request, atual, alunos)
        if salvas:
            messages.success(request, f"{salvas} nota{'s' if salvas != 1 else ''} salva{'s' if salvas != 1 else ''}.")
        for e in erros[:8]:
            messages.error(request, e)
        if not salvas and not erros:
            messages.info(request, "Nenhuma nota foi alterada.")
        return redirect(_url_registro(registro, aba))

    return render(request, 'registro_notas/registro.html', {
        'registro': registro, 'boletim': boletim, 'aba': aba, 'atual': atual, 'alunos': alunos,
        'tem_manuais': atual is not None and any(not a.automatica for a in atual['atividades']),
        'form_aluno': AdicionarAlunoTurmaForm(),
        'credenciais': request.session.pop(f'registro_notas_cred_{registro.pk}', None),
    })


def _bloqueado(request, registro, periodo):
    """Período com as notas enviadas: avisa e devolve True (a ação não é feita)."""
    if periodo.enviado:
        messages.error(request, f"As notas de {periodo.nome} já foram enviadas: atividades e notas desse período não "
                                "podem ser alteradas. Para mudar, use \"Ajuste de notas\" (pede a sua senha).")
        return True
    return False


# Envio das notas do período (fecha) e "Ajuste de notas" (reabre com a senha do professor)
MAX_SENHAS_ERRADAS = 5
BLOQUEIO_SENHA_MIN = 15


def _periodo_do_registro(registro, ordem):
    return get_object_or_404(Periodo, registro=registro, ordem=ordem)


def _bloqueio_senha(request):
    """Minutos restantes de bloqueio depois de muitas senhas erradas (0 = liberado)."""
    agora = timezone.now().timestamp()
    falhas = [t for t in request.session.get('notas_senha_falhas', []) if agora - t < BLOQUEIO_SENHA_MIN * 60]
    request.session['notas_senha_falhas'] = falhas
    if len(falhas) >= MAX_SENHAS_ERRADAS:
        return max(1, round((BLOQUEIO_SENHA_MIN * 60 - (agora - falhas[0])) / 60))
    return 0


@login_required
@user_passes_test(eh_professor_ou_staff)
@require_POST
def enviar_notas(request, pk, ordem):
    """Fecha o período: não dá mais para lançar nem alterar notas, e o aluno deixa de ver "em andamento"."""
    registro = _registro_do_professor(request, pk)
    periodo = _periodo_do_registro(registro, ordem)
    if periodo.enviado:
        messages.info(request, f"As notas de {periodo.nome} já tinham sido enviadas.")
    else:
        sincronizar(registro)               # grava as notas automáticas mais recentes antes de congelar
        periodo.notas_enviadas_em = timezone.now()
        periodo.save(update_fields=['notas_enviadas_em'])
        messages.success(request, f"Notas de {periodo.nome} enviadas. Para mudar alguma, use \"Ajuste de notas\".")
    return redirect(_url_registro(registro, periodo.ordem))


@login_required
@user_passes_test(eh_professor_ou_staff)
def ajuste_notas(request, pk, ordem):
    """Reabre um período com as notas enviadas, depois de confirmar a senha da conta."""
    registro = _registro_do_professor(request, pk)
    periodo = _periodo_do_registro(registro, ordem)
    if not periodo.enviado:
        return redirect(_url_registro(registro, periodo.ordem))
    erro = ''
    bloqueio = _bloqueio_senha(request)
    if request.method == 'POST' and not bloqueio:
        if not request.user.has_usable_password():
            erro = 'Sua conta não tem senha cadastrada: defina uma senha no seu perfil para poder ajustar notas.'
        elif not request.user.check_password(request.POST.get('senha', '')):
            request.session['notas_senha_falhas'] = request.session.get('notas_senha_falhas', []) + [timezone.now().timestamp()]
            bloqueio = _bloqueio_senha(request)
            restantes = MAX_SENHAS_ERRADAS - len(request.session['notas_senha_falhas'])
            erro = 'Senha incorreta.' + (f' Mais {restantes} tentativa{"s" if restantes > 1 else ""} antes do bloqueio.' if restantes > 0 else '')
        else:
            request.session.pop('notas_senha_falhas', None)
            periodo.notas_enviadas_em = None
            periodo.save(update_fields=['notas_enviadas_em'])
            messages.success(request, f"{periodo.nome} reaberto para ajuste. Depois de corrigir, salve e envie as notas de novo.")
            return redirect(_url_registro(registro, periodo.ordem))
    return render(request, 'registro_notas/ajuste_notas.html', {
        'registro': registro, 'periodo': periodo, 'erro': erro, 'bloqueio': bloqueio,
    }, status=400 if erro else 200)


def _ler_decimal(texto):
    texto = (texto or '').strip().replace(',', '.')
    if not texto:
        return None
    return Decimal(texto)


def _ler_data(texto):
    import datetime
    try:
        return datetime.date.fromisoformat((texto or '').strip()) if texto else None
    except ValueError:
        return None


def _salvar_notas(request, bloco, alunos):
    """Campos n_<atividade_pk>_<aluno_pk> das atividades manuais do período. Vazio apaga a nota."""
    salvas, erros = 0, []
    manuais = [a for a in bloco['atividades'] if not a.automatica]
    existentes = {(n.atividade_id, n.aluno_id): n for n in Nota.objects.filter(atividade__in=manuais)}
    with transaction.atomic():
        for atv in manuais:
            for aluno in alunos:
                campo = f"n_{atv.pk}_{aluno.pk}"
                if campo not in request.POST:
                    continue
                nome = aluno.user.get_full_name() or aluno.user.username
                try:
                    valor = _ler_decimal(request.POST[campo])
                except InvalidOperation:
                    erros.append(f"{atv.titulo} · {nome}: \"{request.POST[campo]}\" não é uma nota válida.")
                    continue
                atual = existentes.get((atv.pk, aluno.pk))
                if valor is None:
                    if atual:
                        atual.delete()
                        salvas += 1
                    continue
                if valor < 0 or valor > atv.nota_maxima:
                    erros.append(f"{atv.titulo} · {nome}: a nota vai de 0 a {atv.nota_maxima.normalize():f}.")
                    continue
                valor = valor.quantize(Decimal('0.01'))
                if atual is None:
                    Nota.objects.create(atividade=atv, aluno=aluno, valor=valor)
                    salvas += 1
                elif atual.valor != valor:
                    atual.valor = valor
                    atual.save(update_fields=['valor', 'atualizada_em'])
                    salvas += 1
    return salvas, erros


@login_required
@user_passes_test(eh_professor_ou_staff)
def configurar(request, pk):
    """Regime letivo, quantidade e nomes/datas dos períodos, prova e importações."""
    registro = _registro_do_professor(request, pk)
    regime_anterior = registro.regime
    if request.method == 'POST':
        form = ConfigurarRegistroForm(request.POST, instance=registro)
        erros_periodos = []
        if form.is_valid():
            with transaction.atomic():
                registro = form.save()
                registro.ajustar_periodos(form.cleaned_data['quantidade'], regime_anterior)
                for p in registro.periodos.all():
                    nome = (request.POST.get(f'nome_{p.pk}') or '').strip()[:60]
                    inicio = _ler_data(request.POST.get(f'inicio_{p.pk}'))
                    fim = _ler_data(request.POST.get(f'fim_{p.pk}'))
                    if f'nome_{p.pk}' not in request.POST:
                        continue              # período recém-criado: fica com o nome padrão
                    if inicio and fim and inicio > fim:
                        erros_periodos.append(f"{nome or p.nome}: o início é depois do fim (datas não salvas).")
                        inicio = fim = None
                    if not nome or nome == registro.nome_padrao(p.ordem, regime_anterior):
                        nome = registro.nome_padrao(p.ordem)      # nome padrão acompanha o regime
                    p.nome = nome
                    p.data_inicio, p.data_fim = inicio, fim
                    p.save()
                if 'lista_automaticas' in request.POST:
                    for a in registro.atividades.exclude(origem=Atividade.MANUAL):
                        conta = f'conta_{a.pk}' in request.POST
                        if a.contabilizar != conta:
                            a.contabilizar = conta
                            a.save(update_fields=['contabilizar'])
            for e in erros_periodos:
                messages.warning(request, e)
            messages.success(request, "Configuração do registro salva.")
            if 'continuar' in request.POST:
                return redirect('registro_notas:configurar', pk=registro.uuid)
            return redirect(_url_registro(registro))
    else:
        form = ConfigurarRegistroForm(instance=registro)
    sincronizar(registro)
    return render(request, 'registro_notas/configurar.html', {
        'registro': registro, 'form': form, 'periodos': registro.periodos.order_by('ordem'),
        'automaticas': registro.atividades.exclude(origem=Atividade.MANUAL).select_related('periodo')
                       .order_by('periodo__ordem', 'data', 'pk'),
        'sugestao': RegistroNotas.QUANTIDADE_SUGERIDA, 'nomes': RegistroNotas.NOME_PERIODO,
    })


@login_required
@user_passes_test(eh_professor_ou_staff)
def atividade_form(request, pk, atividade_pk=None):
    """Nova atividade (manual) ou edição de qualquer atividade (automática: só período, tipo, peso e média)."""
    registro = _registro_do_professor(request, pk)
    atividade = get_object_or_404(Atividade, pk=atividade_pk, registro=registro) if atividade_pk else None
    if atividade is not None and _bloqueado(request, registro, atividade.periodo):
        return redirect(_url_registro(registro, atividade.periodo.ordem))
    if not registro.periodos.filter(notas_enviadas_em__isnull=True).exists():
        messages.error(request, "Todos os períodos estão com as notas enviadas. Use \"Ajuste de notas\" para reabrir um.")
        return redirect(_url_registro(registro))
    if request.method == 'POST':
        form = AtividadeForm(request.POST, instance=atividade, registro=registro)
        if form.is_valid():
            nova = form.save(commit=False)
            nova.registro = registro
            nova.save()
            messages.success(request, f"Atividade \"{nova.titulo}\" salva em {nova.periodo.nome}.")
            return redirect(_url_registro(registro, nova.periodo.ordem))
    else:
        inicial = {}
        if atividade is None:
            ordem = request.GET.get('periodo')
            abertos = registro.periodos.filter(notas_enviadas_em__isnull=True)
            periodo = (abertos.filter(ordem=ordem).first() if ordem and ordem.isdigit() else None) \
                or abertos.filter(pk=registro.periodo_atual_id).first() or abertos.first()
            inicial = {'periodo': periodo, 'nota_maxima': registro.escala,
                       'tipo': Atividade.PROVA if request.GET.get('tipo') == 'prova' else Atividade.ATIVIDADE,
                       'contabilizar': True}
        form = AtividadeForm(instance=atividade, registro=registro, initial=inicial)
    return render(request, 'registro_notas/atividade_form.html', {
        'registro': registro, 'form': form, 'atividade': atividade,
    })


@login_required
@user_passes_test(eh_professor_ou_staff)
@require_POST
def alternar_media(request, pk, atividade_pk):
    """Põe ou tira uma atividade (questionário, quiz, prova ou trabalho) da média, direto da tabela."""
    registro = _registro_do_professor(request, pk)
    atividade = get_object_or_404(Atividade, pk=atividade_pk, registro=registro)
    if _bloqueado(request, registro, atividade.periodo):
        return redirect(_url_registro(registro, atividade.periodo.ordem))
    atividade.contabilizar = not atividade.contabilizar
    atividade.save(update_fields=['contabilizar'])
    messages.success(request, f"\"{atividade.titulo}\" " + ("agora entra na média." if atividade.contabilizar
                                                            else "saiu da média (as notas continuam registradas)."))
    return redirect(_url_registro(registro, atividade.periodo.ordem))


@login_required
@user_passes_test(eh_professor_ou_staff)
@require_POST
def atividade_excluir(request, pk, atividade_pk):
    registro = _registro_do_professor(request, pk)
    atividade = get_object_or_404(Atividade, pk=atividade_pk, registro=registro)
    ordem = atividade.periodo.ordem
    if _bloqueado(request, registro, atividade.periodo):
        return redirect(_url_registro(registro, ordem))
    if atividade.automatica:
        messages.error(request, "Atividades automáticas saem do registro quando o questionário/quiz é excluído "
                                "ou deixa a turma. Para tirá-la da média, desmarque \"Entra na média\".")
    else:
        atividade.delete()
        messages.success(request, f"Atividade \"{atividade.titulo}\" excluída com as notas dela.")
    return redirect(_url_registro(registro, ordem))


@login_required
@user_passes_test(eh_professor_ou_staff)
@require_POST
def adicionar_aluno(request, pk):
    """Inclusão prática: vincula conta existente (matrícula/e-mail) ou cadastra aluno novo na turma."""
    registro = _registro_do_professor(request, pk)
    form = AdicionarAlunoTurmaForm(request.POST)
    aba = request.POST.get('p')
    if not form.is_valid():
        for erros in form.errors.values():
            for erro in erros:
                messages.error(request, erro)
        return redirect(_url_registro(registro, aba))
    try:
        r = incluir_aluno(registro.turma, **form.cleaned_data)
    except ErroInclusao as e:
        messages.error(request, f"Aluno não incluído: {e}.")
        return redirect(_url_registro(registro, aba))
    nome = r.aluno.user.get_full_name() or r.aluno.user.username
    if r.situacao == 'ja_na_turma':
        messages.info(request, f"{nome} já está na turma {registro.turma.nome}.")
    elif r.situacao == 'vinculado':
        messages.success(request, f"{nome} ({r.aluno.user.username}) entrou na turma {registro.turma.nome} usando a conta que já existia.")
    else:
        messages.success(request, f"{nome} foi cadastrado(a) na turma {registro.turma.nome}.")
        request.session[f'registro_notas_cred_{registro.pk}'] = {
            'nome': nome, 'matricula': r.aluno.user.username, 'senha': r.senha_provisoria}
    return redirect(_url_registro(registro, aba))


@login_required
@user_passes_test(eh_professor_ou_staff)
def excluir_registro(request, pk):
    registro = _registro_do_professor(request, pk)
    if request.method == 'POST':
        nome = str(registro)
        registro.delete()
        messages.success(request, f"Registro de notas \"{nome}\" excluído. Questionários, quiz e alunos não foram alterados.")
        return redirect('registro_notas:painel')
    return render(request, 'registro_notas/excluir.html', {
        'registro': registro, 'total_manuais': registro.atividades.filter(origem=Atividade.MANUAL).count()})


def _resumo(valores):
    """Média da turma, maior e menor (só de quem tem média)."""
    v = [x for x in valores if x is not None]
    if not v:
        return None
    from .calculo import _q
    return {'media': _q(sum(v) / len(v)), 'maior': max(v), 'menor': min(v), 'com_media': len(v)}


def _fmt(valor):
    """Número no padrão brasileiro para o CSV (vírgula decimal, duas casas)."""
    return '' if valor is None else f"{valor:.2f}".replace('.', ',')


@login_required
@user_passes_test(eh_professor_ou_staff)
def relatorio(request, pk):
    """Relatório das notas da turma: ?periodo=<ordem>|todos, ?conteudo=completo|medias, ?formato=csv."""
    registro = _registro_do_professor(request, pk)
    info = sincronizar(registro)
    alunos = _alunos(registro)
    boletim = calcular(registro, alunos, info)
    escolha = request.GET.get('periodo', 'todos')
    if escolha != 'todos' and not any(str(b['periodo'].ordem) == escolha for b in boletim['periodos']):
        escolha = 'todos'
    # "Todos": períodos sem nenhuma atividade não ganham tabela própria (aparecem no quadro geral)
    blocos = [b for b in boletim['periodos']
              if (escolha == 'todos' and b['atividades']) or str(b['periodo'].ordem) == escolha]
    conteudo = 'medias' if request.GET.get('conteudo') == 'medias' else 'completo'
    for b in blocos:
        b['resumo'] = _resumo([l['media'] for l in b['linhas']])
    resumo_geral = _resumo([g['final'] for g in boletim['geral']])
    from academico.impressao_visual import paleta
    pal = paleta(registro.disciplina)

    if request.GET.get('formato') == 'csv':
        return _relatorio_csv(registro, boletim, blocos, conteudo, escolha)
    return render(request, 'registro_notas/relatorio.html', {
        'registro': registro, 'boletim': boletim, 'blocos': blocos, 'escolha': escolha, 'conteudo': conteudo,
        'resumo_geral': resumo_geral, 'agora': timezone.now(), 'alunos': alunos,
        'peso_atividades': 100 - registro.peso_prova,
        'rodape': f"{registro.disciplina.nome} · {registro.turma.nome} · emitido em {timezone.localtime():%d/%m/%Y}",
        'registro_grad': pal['gradiente'], 'registro_cor': pal['acento'], 'registro_claro': pal['claro'],
    })


def _relatorio_csv(registro, boletim, blocos, conteudo, escolha):
    """CSV para Excel/Planilhas: separador ";", vírgula decimal e BOM (acentos certos no Excel)."""
    import csv
    from django.http import HttpResponse
    from django.utils.text import slugify

    resp = HttpResponse(content_type='text/csv; charset=utf-8')
    nome = slugify(f"notas-{registro.disciplina.nome}-{registro.turma.nome}")[:80] or 'notas'
    resp['Content-Disposition'] = f'attachment; filename="{nome}.csv"'
    resp.write('\ufeff')
    w = csv.writer(resp, delimiter=';')
    cab = ['Aluno', 'Matrícula']
    for b in blocos:
        if conteudo == 'completo':
            for a in b['atividades']:
                extra = '' if a.contabilizar else ' (fora da média)'
                cab.append(f"{b['periodo'].nome} · {a.titulo}{' [prova]' if a.e_prova else ''}{extra} (vale {_fmt(a.nota_maxima)})")
        cab.append(f"Média {b['periodo'].nome}")
    if escolha == 'todos':
        cab.append('Média geral')
    w.writerow(cab)
    geral = {g['aluno'].pk: g['final'] for g in boletim['geral']}
    for i, aluno in enumerate(boletim['geral']):
        al = aluno['aluno']
        linha = [al.user.get_full_name() or al.user.username, al.user.username]
        for b in blocos:
            l = b['linhas'][i]
            if conteudo == 'completo':
                for c in l['celulas']:
                    linha.append('n/a' if c['situacao'] == 'na' else ('0,00' if c['situacao'] == 'zero' else _fmt(c['valor'])))
            linha.append(_fmt(l['media']))
        if escolha == 'todos':
            linha.append(_fmt(geral[al.pk]))
        w.writerow(linha)
    return resp


# ---------------------------------------------------------------- aluno
def boletins_do_aluno(aluno, registros):
    """Boletim individual (só as notas deste aluno) de cada registro: usado em "Minhas notas" e,
    para o professor, na ficha e no progresso do aluno."""
    boletins = []
    for r in registros:
        if not r.periodos.exists():
            continue
        b = calcular(r, [aluno], sincronizar(r))
        periodos = []
        for bloco in b['periodos']:
            linha = bloco['linhas'][0]
            periodos.append({'periodo': bloco['periodo'], 'linha': linha, 'tem_provas': bloco['tem_provas'],
                             'celulas': [c for c in linha['celulas'] if c['situacao'] != 'na']})
        boletins.append({'registro': r, 'periodos': periodos, 'final': b['geral'][0]['final'], 'escala': b['escala']})
    return boletins


def boletins_para_professor(user, aluno, turma=None):
    """Registros do professor (staff: todos) nas turmas do aluno; com turma, só os daquela turma."""
    regs = RegistroNotas.objects.filter(turma__in=aluno.turmas.all()).select_related('disciplina', 'turma', 'professor')
    if not user.is_staff:
        regs = regs.filter(professor=user)
    if turma is not None:
        regs = regs.filter(turma=turma)
    return boletins_do_aluno(aluno, regs.order_by('disciplina__nome', 'turma__nome'))


@login_required
@user_passes_test(_eh_aluno)
def minhas_notas(request):
    """Boletim do aluno: só as próprias notas, de cada disciplina/turma que tem registro visível."""
    from academico.permissoes import exigir_conteudo_disponivel
    from acesso.excecoes import ConteudoSuspenso

    aluno = Aluno.objects.filter(user=request.user).first()
    boletins = []
    if aluno:
        visiveis = []
        for r in (RegistroNotas.objects.filter(turma__in=aluno.turmas.all(), visivel_aluno=True)
                  .select_related('disciplina', 'turma', 'professor').order_by('disciplina__nome')):
            try:
                exigir_conteudo_disponivel(r.disciplina)
            except ConteudoSuspenso:
                continue
            visiveis.append(r)
        boletins = boletins_do_aluno(aluno, visiveis)
    return render(request, 'registro_notas/minhas_notas.html', {'boletins': boletins})
