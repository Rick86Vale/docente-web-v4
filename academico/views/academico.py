# Path: academico/views/academico.py

from django.contrib.auth.decorators import user_passes_test
from ..permissoes import eh_professor_ou_staff
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from ..models import AreaConhecimento, Turma, Instituicao, Aluno, Disciplina
from ..forms import TurmaForm, InstituicaoForm, AreaConhecimentoForm
from usuarios.views import eh_professor


# --- 0. UTILS ---
def verificar_senha_e_executar(request, acao_func, pk=None):
    """Função utilitária para exigir senha antes de ações destrutivas."""
    if request.method == 'POST':
        senha = request.POST.get('password_confirm')
        if request.user.check_password(senha):
            return acao_func(request, pk)
        else:
            messages.error(request, "Senha incorreta. Ação cancelada.")
    return render(request, 'academico/confirmar_senha.html', {'pk': pk})

# --- 1. INDEX ---
@login_required
def index(request):
    """Página inicial: cada perfil tem a sua (Admin mantém o painel original)."""
    from ..home import contexto_home_aluno, contexto_home_professor

    from usuarios.papeis import eh_administrador
    user = request.user
    if eh_administrador(user):
        return redirect('dashboard_indicadores')   # o administrador começa pela Gestão de Indicadores
    if user.tipo_usuario == 'PROFESSOR':
        return render(request, 'home/professor.html', contexto_home_professor(user))
    return render(request, 'home/aluno.html', contexto_home_aluno(user))

@login_required
@user_passes_test(eh_professor)
def area_professor(request):
    """Área do professor: atalhos, números, primeiros passos e turmas (antes ficavam no alto da home)."""
    from ..home import contexto_home_professor
    return render(request, 'home/area_professor.html', contexto_home_professor(request.user))

# --- 2. INSTITUIÇÕES ---
@login_required
@user_passes_test(eh_professor)
def criar_instituicao(request):
    if request.method == 'POST':
        form = InstituicaoForm(request.POST)
        if form.is_valid():
            inst = form.save(commit=False)
            inst.professor = request.user
            inst.save()
            return redirect('listar_instituicoes')
    return render(request, 'academico/criar_instituicao.html', {'form': InstituicaoForm()})

@login_required
@user_passes_test(eh_professor_ou_staff)
def listar_instituicoes(request):
    instituicoes = Instituicao.objects.filter(professor=request.user)
    return render(request, 'academico/listar_instituicoes.html', {'instituicoes': instituicoes})

@login_required
@user_passes_test(eh_professor_ou_staff)
def editar_instituicao(request, pk):
    inst = get_object_or_404(Instituicao, pk=pk, professor=request.user)
    def acao_editar(req, p):
        form = InstituicaoForm(req.POST, instance=inst)
        if form.is_valid():
            form.save()
            return redirect('listar_instituicoes')
        return render(req, 'academico/criar_instituicao.html', {'form': form})
    if request.method == 'POST': return verificar_senha_e_executar(request, acao_editar, pk)
    return render(request, 'academico/criar_instituicao.html', {'form': InstituicaoForm(instance=inst)})

@login_required
@user_passes_test(eh_professor_ou_staff)
def excluir_instituicao(request, pk):
    def acao_excluir(req, p):
        get_object_or_404(Instituicao, pk=p, professor=req.user).delete()
        return redirect('listar_instituicoes')
    return verificar_senha_e_executar(request, acao_excluir, pk)

# --- 3. TURMAS ---
@login_required
@user_passes_test(eh_professor)
def criar_turma(request):
    if request.method == 'POST':
        form = TurmaForm(request.POST, user=request.user)
        if form.is_valid():
            form.save()
            return redirect('listar_turmas')
    else:
        form = TurmaForm(user=request.user)
    return render(request, 'academico/turmas/criar_turma.html', {'form': form})

@login_required
@user_passes_test(eh_professor_ou_staff)
def listar_turmas(request):
    turmas = Turma.objects.filter(professor=request.user).order_by('instituicao__nome', 'nome')
    return render(request, 'academico/turmas/listar_turmas.html', {'turmas': turmas})

@login_required
def detalhes_turma(request, pk):
    turma = get_object_or_404(Turma, pk=pk, professor=request.user)
    return render(request, 'academico/turmas/detalhes_turma.html', {'turma': turma})

@login_required
def editar_turma(request, pk):
    turma = get_object_or_404(Turma, pk=pk, professor=request.user)
    if request.method == 'POST':
        form = TurmaForm(request.POST, instance=turma, user=request.user)
        if form.is_valid():
            form.save()
            return redirect('listar_turmas')
    else:
        form = TurmaForm(instance=turma, user=request.user)
    return render(request, 'academico/turmas/criar_turma.html', {'form': form})

@login_required
@user_passes_test(eh_professor_ou_staff)
def excluir_turma(request, pk):
    """Exclui a turma do professor: tela de aviso (o que será apagado) + confirmação com a senha."""
    turma = get_object_or_404(Turma, pk=pk, professor=request.user)
    erro = ''
    if request.method == 'POST':
        if request.user.check_password(request.POST.get('password_confirm') or ''):
            nome = turma.nome
            turma.delete()
            messages.success(request, f"Turma “{nome}” excluída.")
            return redirect('listar_turmas')
        erro = "Senha incorreta. A turma não foi excluída."
    impacto = {
        'alunos': turma.alunos_na_turma.count(),
        'avisos': turma.avisos.count(),
        'eventos': turma.eventos.count(),
        'disciplinas': turma.disciplinas.count(),
        'questionarios': turma.questionarios_atribuidos.count(),
        'quizzes': turma.partidas_quiz.count(),
    }
    return render(request, 'academico/turmas/excluir_turma.html',
                  {'turma': turma, 'impacto': impacto, 'erro': erro}, status=400 if erro else 200)

@login_required
@user_passes_test(eh_professor)
def remover_aluno_turma(request, aluno_id):
    aluno = get_object_or_404(Aluno, pk=aluno_id, turmas__professor=request.user)
    aluno.turma = None
    aluno.save()
    messages.success(request, f"Matrícula do aluno {aluno.user.username} removida com sucesso.")
    return redirect('listar_alunos_turma', turma_id=aluno.turma_id if aluno.turma else 1)

def _eh_aluno(user):
    return user.is_authenticated and getattr(user, 'tipo_usuario', None) == 'ALUNO'


@login_required
@user_passes_test(_eh_aluno)
def listar_turmas_aluno(request):
    """"Minhas turmas" (só no perfil de aluno): as turmas em que o aluno está matriculado e as disciplinas de cada uma."""
    from django.db.models import Prefetch
    from acesso.services import professores_com_alunos_bloqueados
    turmas = (Turma.objects.filter(alunos_na_turma__user=request.user).distinct()
              .select_related('professor', 'instituicao')
              .prefetch_related(Prefetch('disciplinas', queryset=Disciplina.objects.order_by('nome')))
              .order_by('-ano', 'nome'))
    return render(request, 'academico/listar_turmas_aluno.html', {
        'turmas': turmas,
        # Professores sem acesso há mais de 90 dias: as disciplinas deles aparecem como indisponíveis
        'professores_suspensos': professores_com_alunos_bloqueados(),
    })

# --- 4. ÁREAS DO CONHECIMENTO ---
@login_required
@user_passes_test(eh_professor_ou_staff)
def criar_area(request):
    if request.method == 'POST':
        form = AreaConhecimentoForm(request.POST)
        if form.is_valid():
            area = form.save(commit=False)
            area.professor = request.user
            area.save()
            return redirect('listar_areas')
    return render(request, 'academico/criar_area.html', {'form': AreaConhecimentoForm()})

@login_required
@user_passes_test(eh_professor_ou_staff)
def listar_areas(request):
    areas = AreaConhecimento.objects.filter(professor=request.user)
    return render(request, 'academico/lista_areas.html', {'areas': areas})

@login_required
@user_passes_test(eh_professor_ou_staff)
def editar_area(request, pk):
    area = get_object_or_404(AreaConhecimento, pk=pk, professor=request.user)
    def acao_editar(req, p):
        form = AreaConhecimentoForm(req.POST, instance=area)
        if form.is_valid():
            form.save()
            return redirect('listar_areas')
        return render(req, 'academico/criar_area.html', {'form': form})
    if request.method == 'POST': return verificar_senha_e_executar(request, acao_editar, pk)
    return render(request, 'academico/criar_area.html', {'form': AreaConhecimentoForm(instance=area)})

@login_required
@user_passes_test(eh_professor_ou_staff)
def excluir_area(request, pk):
    area = get_object_or_404(AreaConhecimento, pk=pk, professor=request.user)
    
    def acao_excluir(req, p):
        area.delete()
        messages.success(req, "Área excluída com sucesso.")
        return redirect('listar_areas')
        
    return verificar_senha_e_executar(request, acao_excluir, pk)