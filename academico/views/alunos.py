# Path: academico/views/alunos.py

# Módulo responsável pela listagem global de alunos sob a perspectiva do professor ou administrador, filtrando estudantes vinculados às turmas e instituições do usuário autenticado.

import csv
import io
from django.contrib import messages
from django.db import models
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.hashers import identify_hasher
from django.db import transaction
from django.views.decorators.http import require_POST
from academico.models import Aluno, AulaLida, Disciplina, NotaAluno, Turma
from academico.alunos_turma import gerar_senha_provisoria
from registro_notas.views import boletins_para_professor
from academico.forms import ConfirmarSenhaProfessorForm
from usuarios.views import eh_professor



def eh_professor_ou_admin(user):
    return user.is_authenticated and (user.is_staff or eh_professor(user))

@login_required
@user_passes_test(eh_professor_ou_admin)
def listar_alunos_professor(request):
    user = request.user
    
    if user.is_staff or getattr(user, 'tipo_usuario', None) == 'ADMIN':
        # Admin vê todos os alunos do sistema
        alunos = Aluno.objects.all().distinct().order_by('user__first_name', 'user__username')
    else:
        # Professor vê apenas os alunos matriculados nas turmas dele.
        turmas_do_professor = Turma.objects.filter(professor=user)
        
        # Busca todos os alunos dessas turmas sem duplicar registros
        alunos = Aluno.objects.filter(turmas__in=turmas_do_professor).distinct().order_by('user__first_name', 'user__username')

    alunos = alunos.select_related('user').prefetch_related('turmas')
    return render(request, 'academico/alunos/listar_alunos.html', {'alunos': alunos})


# ---------------------------------------------------------------------------
# Dados individuais, nova senha provisória e exclusão de aluno
#
# PERMISSÃO (todas as views abaixo):
#   1. @user_passes_test(eh_professor_ou_admin) -> professor ou staff
#   2. _aluno_visivel(): o professor só alcança alunos matriculados nas turmas DELE
#      (404 para os demais); staff alcança todos — a mesma regra da listagem.
#   3. Excluir a conta: o professor só pode se TODAS as turmas do aluno forem dele
#      (_pode_excluir), para não apagar dados de turmas de outros professores.
# ---------------------------------------------------------------------------
def _aluno_visivel(request, pk):
    qs = Aluno.objects.select_related('user')
    if not request.user.is_staff:
        qs = qs.filter(turmas__professor=request.user).distinct()
    return get_object_or_404(qs, pk=pk, user__tipo_usuario='ALUNO')


def _pode_excluir(user, aluno):
    return user.is_staff or not aluno.turmas.exclude(professor=user).exists()


def _info_senha(usuario):
    """Descreve como a senha está guardada (o texto original nunca é armazenado)."""
    if not usuario.password:
        return {'situacao': 'Nenhuma senha definida.', 'algoritmo': None, 'iteracoes': None}
    if not usuario.has_usable_password():
        return {'situacao': 'Login por senha desativado para esta conta.', 'algoritmo': None, 'iteracoes': None}
    try:
        hasher = identify_hasher(usuario.password)
        partes = usuario.password.split('$')  # ex.: pbkdf2_sha256$<iterações>$<sal>$<hash>
        iteracoes = int(partes[1]) if len(partes) >= 4 and partes[1].isdigit() else None
        return {'situacao': 'Guardada criptografada (hash irreversível).',
                'algoritmo': hasher.algorithm, 'iteracoes': iteracoes}
    except ValueError:
        return {'situacao': 'Formato de senha não reconhecido.', 'algoritmo': None, 'iteracoes': None}


def _dados_apagados_junto(aluno):
    from questoes.models import TentativaQuestionario, TentativaQuiz
    return {
        'aulas_lidas': AulaLida.objects.filter(aluno=aluno).count(),
        'tentativas_questionarios': TentativaQuestionario.objects.filter(aluno=aluno.user).count(),
        'tentativas_quizzes': TentativaQuiz.objects.filter(aluno=aluno.user).count(),
        'notas': NotaAluno.objects.filter(aluno=aluno).count(),
    }


@login_required
@user_passes_test(eh_professor_ou_admin)
def detalhe_aluno(request, pk):
    from questoes.models import TentativaQuestionario
    aluno = _aluno_visivel(request, pk)
    usuario = aluno.user
    turmas = aluno.turmas.select_related('professor', 'instituicao').order_by('-ano', 'nome')
    minhas = turmas if request.user.is_staff else turmas.filter(professor=request.user)
    disciplinas = Disciplina.objects.filter(turmas__in=minhas).distinct().order_by('nome')
    progresso = []
    for d in disciplinas:
        publicadas = d.aulas.filter(publicado=True).count()
        lidas = AulaLida.objects.filter(aluno=aluno, aula__disciplina=d).count()
        progresso.append({'disciplina': d, 'publicadas': publicadas, 'lidas': lidas,
                          'pct': round(100 * lidas / publicadas) if publicadas else 0})
    tentativas = (TentativaQuestionario.objects.filter(aluno=usuario, finalizado=True)
                  .select_related('questionario').order_by('-id'))
    if not request.user.is_staff:
        tentativas = tentativas.filter(questionario__criador=request.user)
    notas = NotaAluno.objects.filter(aluno=aluno).select_related('disciplina').order_by('disciplina__nome', 'titulo')
    if not request.user.is_staff:
        notas = notas.filter(professor=request.user)

    return render(request, 'academico/alunos/detalhe_aluno.html', {
        'aluno': aluno, 'usuario': usuario, 'turmas': turmas,
        'ids_minhas_turmas': set(minhas.values_list('pk', flat=True)),
        'progresso': progresso, 'tentativas': tentativas[:20], 'notas': notas,
        'senha': _info_senha(usuario),
        # Senha provisória recém-gerada: exibida UMA vez e removida da sessão
        'nova_senha': request.session.pop(f'nova_senha_aluno_{aluno.pk}', None),
        'pode_excluir': _pode_excluir(request.user, aluno),
        'boletins': boletins_para_professor(request.user, aluno),
    })


@login_required
@user_passes_test(eh_professor_ou_admin)
def redefinir_senha_aluno(request, pk):
    """Gera uma nova senha provisória (a anterior deixa de valer). Exige a senha do professor."""
    aluno = _aluno_visivel(request, pk)
    form = ConfirmarSenhaProfessorForm(request.POST or None, usuario=request.user,
                                       erro_senha="Senha incorreta. A senha do aluno não foi alterada.")
    if request.method == 'POST' and form.is_valid():
        nova = gerar_senha_provisoria()
        aluno.user.set_password(nova)
        aluno.user.save(update_fields=['password'])
        request.session[f'nova_senha_aluno_{aluno.pk}'] = nova
        messages.success(request, "Nova senha provisória gerada. Entregue-a ao aluno; ela aparece só agora.")
        return redirect('detalhe_aluno', pk=aluno.pk)
    return render(request, 'academico/alunos/confirmar_acao_aluno.html', {
        'aluno': aluno, 'form': form, 'acao': 'senha',
    })


@login_required
@user_passes_test(eh_professor_ou_admin)
def excluir_aluno(request, pk):
    """Exclui a CONTA do aluno (e os dados dele). GET mostra a confirmação; só executa por POST com a senha."""
    aluno = _aluno_visivel(request, pk)
    if not _pode_excluir(request.user, aluno):
        outras = aluno.turmas.exclude(professor=request.user)
        messages.error(request, "Este aluno também está em turma(s) de outro professor ("
                       + ", ".join(t.nome for t in outras) + "). Excluir a conta apagaria os dados dele nessas turmas; "
                       "remova-o apenas das suas turmas.")
        return redirect('detalhe_aluno', pk=aluno.pk)

    form = ConfirmarSenhaProfessorForm(request.POST or None, usuario=request.user,
                                       erro_senha="Senha incorreta. O aluno não foi excluído.")
    if request.method == 'POST' and form.is_valid():
        nome = aluno.user.get_full_name() or aluno.user.username
        matricula = aluno.user.username
        with transaction.atomic():
            aluno.user.delete()  # em cascata: perfil Aluno, aulas lidas, tentativas e notas
        messages.success(request, f"A conta de {nome} ({matricula}) foi excluída do sistema.")
        return redirect('listar_alunos')
    return render(request, 'academico/alunos/confirmar_acao_aluno.html', {
        'aluno': aluno, 'form': form, 'acao': 'excluir',
        'turmas': aluno.turmas.all(), 'apagados': _dados_apagados_junto(aluno),
    })


@login_required
@user_passes_test(eh_professor_ou_admin)
def importar_notas_csv(request):
    if request.method == 'POST':
        csv_file = request.FILES.get('arquivo_csv')
        if not csv_file or not csv_file.name.endswith('.csv'):
            messages.error(request, "Por favor, envie um arquivo CSV válido.")
            return redirect('importar_notas_csv')

        try:
            decoded_file = csv_file.read().decode('utf-8')
            io_string = io.StringIO(decoded_file)
            reader = csv.reader(io_string)
            
            importados_count = 0
            for row in reader:
                if not row or len(row) < 4: continue # Precisa de Matricula, Disciplina e pelo menos 1 Título/Nota
                
                matricula = row[0].strip()
                disciplina_termo = row[1].strip()
                
                try:
                    aluno = Aluno.objects.get(user__username=matricula)
                    
                    # Tenta buscar a disciplina pelo ID, Código ou Nome Exato cadastrado pelo professor
                    disciplina = Disciplina.objects.filter(
                        models.Q(pk=disciplina_termo) | 
                        models.Q(codigo__iexact=disciplina_termo) | 
                        models.Q(nome__iexact=disciplina_termo),
                        professor=request.user
                    ).first()

                    pares = row[2:]
                    for i in range(0, len(pares) - 1, 2):
                        titulo = pares[i].strip()
                        nota_val = float(pares[i+1].strip().replace(',', '.'))
                        
                        NotaAluno.objects.update_or_create(
                            aluno=aluno, 
                            disciplina=disciplina, 
                            titulo=titulo, 
                            professor=request.user,
                            defaults={'nota': nota_val}
                        )
                        importados_count += 1
                except (Aluno.DoesNotExist, ValueError):
                    continue
                    
            messages.success(request, f"Importação concluída! {importados_count} notas registradas com sucesso.")
        except Exception as e:
            messages.error(request, f"Erro ao processar o arquivo: {e}")
            
    return render(request, 'academico/notas/importar_notas.html')