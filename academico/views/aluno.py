# Path: academico/views/aluno.py

# Módulo responsável pelo gerenciamento de alunos, incluindo listagem de turmas, processos de matrícula (via link direto ou código de convite) e remoção de estudantes sob validação de permissão de professor.

import csv

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import HttpResponse
from django.views.decorators.http import require_POST
from ..models import Aluno, Turma
from ..alunos_turma import ErroInclusao, importar_alunos_csv, incluir_aluno
from ..forms import AdicionarAlunoTurmaForm, ConfirmarSenhaProfessorForm, ImportarAlunosCSVForm
from django.contrib import messages
from usuarios.views import eh_professor



# ---------------------------------------------------------------------------
# Gerenciamento de alunos da turma (somente o professor dono da turma)
#
# PERMISSÃO: verificada em dois níveis, em todas as views abaixo:
#   1. @user_passes_test(eh_professor)  -> tipo_usuario == 'PROFESSOR' (usuarios/views.py)
#   2. _turma_do_professor()            -> a turma precisa ser do professor logado (404 se não for)
# ---------------------------------------------------------------------------
def _turma_do_professor(request, turma_id):
    return get_object_or_404(Turma, pk=turma_id, professor=request.user)


def _chave_sessao(turma):
    return f"resultado_alunos_turma_{turma.pk}"


@login_required
@user_passes_test(eh_professor)
def listar_alunos_turma(request, turma_id):
    turma = _turma_do_professor(request, turma_id)
    alunos = (Aluno.objects.filter(turmas=turma).select_related('user').prefetch_related('turmas')
              .order_by('user__first_name', 'user__last_name', 'user__username'))
    # Resultado da última inclusão/importação: exibido UMA vez (traz as senhas provisórias)
    resultado = request.session.pop(_chave_sessao(turma), None)
    return render(request, 'academico/listar_alunos_turma.html', {
        'turma': turma,
        'alunos': alunos,
        'disciplinas': turma.disciplinas.all(),
        'form_manual': AdicionarAlunoTurmaForm(),
        'form_csv': ImportarAlunosCSVForm(),
        'resultado': resultado,
    })


@login_required
@user_passes_test(eh_professor)
@require_POST
def adicionar_aluno_turma(request, turma_id):
    turma = _turma_do_professor(request, turma_id)
    form = AdicionarAlunoTurmaForm(request.POST)
    if not form.is_valid():
        for erros in form.errors.values():  # inclui os erros gerais (__all__)
            for erro in erros:
                messages.error(request, erro)
        return redirect('listar_alunos_turma', turma_id=turma.pk)
    try:
        r = incluir_aluno(turma, **form.cleaned_data)
    except ErroInclusao as e:
        messages.error(request, f"Aluno não incluído: {e}.")
        return redirect('listar_alunos_turma', turma_id=turma.pk)

    nome = r.aluno.user.get_full_name() or r.aluno.user.username
    if r.situacao == "ja_na_turma":
        messages.info(request, f"{nome} ({r.aluno.user.username}) já estava nesta turma.")
    elif r.situacao == "vinculado":
        messages.success(request, f"{nome} ({r.aluno.user.username}) foi vinculado(a) à turma usando a conta que já existia.")
    else:
        messages.success(request, f"{nome} foi cadastrado(a) e incluído(a) na turma.")
        request.session[_chave_sessao(turma)] = {
            'credenciais': [{'nome': nome, 'matricula': r.aluno.user.username, 'senha': r.senha_provisoria,
                             'email': r.aluno.user.email}],
            'ignorados': [],
        }
    return redirect('listar_alunos_turma', turma_id=turma.pk)


@login_required
@user_passes_test(eh_professor)
@require_POST
def importar_alunos_turma_csv(request, turma_id):
    turma = _turma_do_professor(request, turma_id)
    form = ImportarAlunosCSVForm(request.POST, request.FILES)
    if not form.is_valid():
        for erros in form.errors.values():
            for erro in erros:
                messages.error(request, erro)
        return redirect('listar_alunos_turma', turma_id=turma.pk)

    r = importar_alunos_csv(form.cleaned_data['arquivo'], turma)
    if r.erro_arquivo:
        messages.error(request, f"Importação não realizada: {r.erro_arquivo}.")
        return redirect('listar_alunos_turma', turma_id=turma.pk)

    partes = [f"{r.adicionados} aluno(s) adicionado(s)"]
    if r.criados:
        partes.append(f"{len(r.criados)} com conta nova")
    if r.vinculados:
        partes.append(f"{len(r.vinculados)} com conta já existente")
    resumo = f"Importação concluída: {', '.join(partes)}"
    if r.ja_na_turma:
        resumo += f"; {len(r.ja_na_turma)} já estava(m) na turma"
    if r.ignorados:
        resumo += f"; {len(r.ignorados)} linha(s) ignorada(s) — veja o relatório abaixo"
    (messages.warning if r.ignorados or not r.adicionados else messages.success)(request, resumo + ".")

    request.session[_chave_sessao(turma)] = {
        'credenciais': [{'nome': a.user.get_full_name(), 'matricula': a.user.username, 'senha': senha,
                         'email': a.user.email} for _, a, senha in r.criados],
        'ignorados': [{'linha': linha, 'motivo': motivo} for linha, motivo in r.ignorados],
    }
    return redirect('listar_alunos_turma', turma_id=turma.pk)


@login_required
@user_passes_test(eh_professor)
def modelo_csv_alunos(request, turma_id):
    """Planilha-modelo para a importação (separador ';', UTF-8 com BOM para abrir no Excel)."""
    turma = _turma_do_professor(request, turma_id)
    resposta = HttpResponse(content_type='text/csv; charset=utf-8')
    resposta['Content-Disposition'] = f'attachment; filename="modelo_alunos_{turma.codigo_convite}.csv"'
    resposta.write("\ufeff")
    escritor = csv.writer(resposta, delimiter=';')
    escritor.writerow(['nome', 'sobrenome', 'email', 'matricula'])
    escritor.writerow(['Ana', 'Souza Lima', 'ana.lima@example.com', ''])
    escritor.writerow(['Bruno', 'Carvalho', '', ''])
    escritor.writerow(['', '', '', 'NJT2026162'])
    return resposta


@login_required
def ver_disciplinas_do_aluno(request):
    # Tenta buscar o aluno, se não existir, evita o erro 404
    aluno, created = Aluno.objects.get_or_create(user=request.user)
    
    # Se o aluno acabou de ser criado (ex: primeiro acesso), 
    # ele ainda não terá turmas, então turmas será um QuerySet vazio.
    turmas = aluno.turmas.all() 
    from acesso.services import professores_com_alunos_bloqueados
    return render(request, 'academico/disciplinas_aluno.html', {
        'turmas': turmas,
        # Professores sem acesso há mais de 90 dias: as disciplinas deles aparecem como indisponíveis
        'professores_suspensos': professores_com_alunos_bloqueados(),
    })

def _so_aluno(request):
    """Só contas de aluno entram em turmas pelo link ou pelo código (professor e administração não)."""
    if getattr(request.user, 'tipo_usuario', None) == 'ALUNO' and not request.user.is_staff:
        return True
    messages.error(request, "O link e o código de turma são para contas de aluno. "
                            "Para incluir alguém na turma, use a lista de alunos da turma.")
    return False


@login_required
def matricular_aluno_manual(request, turma_id=None):
    """Matrícula do aluno pelo link da turma (abre uma confirmação; entra só pelo botão, com CSRF)
    ou pelo código digitado (com limite de tentativas). Nos dois casos, só se o convite estiver ativo."""
    from core import limites
    if not _so_aluno(request):
        return redirect('index')

    if turma_id:
        turma = get_object_or_404(Turma.objects.select_related('professor', 'instituicao'), pk=turma_id)
        if Aluno.objects.filter(user=request.user, turmas=turma).exists():
            messages.info(request, f"Você já está na turma {turma.nome}.")
            return redirect('ver_disciplinas_aluno')
        if request.method == 'POST' and turma.convite_ativo:
            aluno, _ = Aluno.objects.get_or_create(user=request.user)
            aluno.turmas.add(turma)
            messages.success(request, f"Matrícula realizada na turma: {turma.nome}")
            return redirect('ver_disciplinas_aluno')
        return render(request, 'academico/turmas/confirmar_matricula.html', {'turma': turma})

    if request.method == 'POST':
        if limites.bloqueado('codigo-turma', request.user.pk, limites.CODIGO_TURMA_POR_USUARIO):
            messages.error(request, "Muitas tentativas com códigos errados. Aguarde 15 minutos e tente de novo.")
            return redirect('ver_disciplinas_aluno')
        codigo = ''.join(request.POST.get('turma_codigo', '').split()).upper()   # ignora espaços e minúsculas
        turma = Turma.objects.filter(codigo_convite=codigo, convite_ativo=True).first() if codigo else None
        if turma:
            aluno, _ = Aluno.objects.get_or_create(user=request.user)
            aluno.turmas.add(turma)
            messages.success(request, f"Matrícula realizada na turma: {turma.nome}")
        else:
            limites.registrar_falha('codigo-turma', request.user.pk)
            messages.error(request, "Código de turma não encontrado, ou a turma não está aceitando matrículas.")

    return redirect('ver_disciplinas_aluno')


@login_required
@user_passes_test(eh_professor)
@require_POST
def alternar_convite_turma(request, turma_id):
    """Abre ou encerra as matrículas pelo link e pelo código da turma."""
    turma = _turma_do_professor(request, turma_id)
    turma.convite_ativo = not turma.convite_ativo
    turma.save(update_fields=['convite_ativo'])
    if turma.convite_ativo:
        messages.success(request, "Matrículas abertas: o link e o código da turma voltaram a funcionar.")
    else:
        messages.success(request, "Matrículas encerradas: o link e o código da turma não aceitam mais alunos. "
                                  "Você ainda pode incluir alunos pela lista da turma.")
    return redirect('detalhes_turma', pk=turma.pk)

@login_required
@user_passes_test(eh_professor)
def remover_aluno_turma(request, turma_id, aluno_id):
    """
    Remove o aluno DA TURMA (a conta dele continua existindo, inclusive em outras turmas).
    GET mostra a confirmação; a remoção só acontece por POST com a senha correta do professor.
    """
    turma = _turma_do_professor(request, turma_id)
    aluno = get_object_or_404(Aluno.objects.select_related('user'), pk=aluno_id, turmas=turma)
    form = ConfirmarSenhaProfessorForm(request.POST or None, usuario=request.user)
    if request.method == 'POST':
        if form.is_valid():
            aluno.turmas.remove(turma)
            nome = aluno.user.get_full_name() or aluno.user.username
            messages.success(request, f"{nome} ({aluno.user.username}) foi removido(a) da turma {turma.nome}.")
            return redirect('listar_alunos_turma', turma_id=turma.pk)
    return render(request, 'academico/alunos/confirmar_remocao_aluno.html', {
        'turma': turma, 'aluno': aluno, 'form': form,
        'outras_turmas': aluno.turmas.exclude(pk=turma.pk),
    })
