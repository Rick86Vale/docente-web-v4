#path: usuarios/views.py
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from .papeis import eh_administrador
from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LoginView
from django.db.models import F
from django.shortcuts import render, redirect
from django.urls import reverse_lazy
from django.views.generic.edit import CreateView
from django.views.generic.base import TemplateView

from .forms import AlunoRegistrationForm, ProfessorRegistrationForm
from .models import CustomUser
from academico.models import AreaConhecimento, Disciplina, Turma
from indicadores.services import get_indicadores_professor
from questoes.models import Questao, Questionario

# --- Views de Perfil e Registro ---
@login_required
def perfil_usuario(request):
    usuario = request.user
    contexto = {'user': usuario, 'iniciais': _iniciais(usuario)}
    if usuario.tipo_usuario == 'PROFESSOR':
        contexto['numeros'] = [
            ('Turmas', Turma.objects.filter(professor=usuario).count()),
            ('Disciplinas', Disciplina.objects.filter(professor=usuario).count()),
            ('Questões', Questao.objects.filter(disciplina__professor=usuario).count()),
            ('Questionários', Questionario.objects.filter(criador=usuario).count()),
        ]
    elif usuario.tipo_usuario == 'ALUNO':
        aluno = getattr(usuario, 'aluno', None)
        contexto['turmas_aluno'] = list(aluno.turmas.order_by('nome')) if aluno else []
    return render(request, 'usuarios/perfil.html', contexto)


def _iniciais(usuario):
    """Mesmas iniciais do avatar do menu do topo (navbar.html)."""
    if usuario.first_name:
        return (usuario.first_name[:1] + usuario.last_name[:1]).upper()
    return usuario.username[:1].upper()

class AlunoRegisterView(CreateView):
    form_class = AlunoRegistrationForm
    template_name = 'usuarios/registro.html'
    success_url = reverse_lazy('registro_sucesso')

    def form_valid(self, form):
        self.request.session['novo_aluno_id'] = form.save().id
        return super().form_valid(form)

class ProfessorRegisterView(CreateView):
    form_class = ProfessorRegistrationForm
    template_name = 'usuarios/registro_professor.html'
    success_url = reverse_lazy('login')

class RegistroSucessoView(TemplateView):
    template_name = 'usuarios/registro_sucesso.html'

    def get(self, request, *args, **kwargs):
        # Sem cadastro recente na sessão (acesso direto ao endereço): vai para o login
        if not CustomUser.objects.filter(id=request.session.get('novo_aluno_id')).exists():
            return redirect('login')
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['aluno'] = CustomUser.objects.get(id=self.request.session.get('novo_aluno_id'))
        return context

# --- Login ---
class LoginComLimiteForm(AuthenticationForm):
    """Explica o bloqueio temporário em vez de só dizer "senha incorreta"."""

    def clean(self):
        from .autenticacao import login_bloqueado
        if login_bloqueado(self.request, self.data.get('username') or ''):
            raise forms.ValidationError(
                "Muitas tentativas de login sem sucesso. Por segurança, aguarde 15 minutos e tente de novo.",
                code='bloqueado')
        return super().clean()


class CustomLoginView(LoginView):
    template_name = 'usuarios/login.html'
    authentication_form = LoginComLimiteForm

    def get_success_url(self):
        return reverse_lazy('index')

# --- Dashboards e Segurança ---
def eh_aluno(user):
    return user.is_authenticated and user.tipo_usuario == 'ALUNO'

def eh_professor(user):
    return user.is_authenticated and user.tipo_usuario == 'PROFESSOR'

@user_passes_test(eh_aluno, login_url='login')
def dashboard_aluno(request):
    areas = AreaConhecimento.objects.all()
    orfas = Disciplina.objects.filter(area__isnull=True)
    return render(request, 'home.html', {'areas': areas, 'orfas': orfas})

@login_required
@user_passes_test(eh_professor, login_url='login')
def dashboard_professor(request):
    indicadores = get_indicadores_professor(request.user)
    # Turmas do professor agrupadas pela instituição no template (turmas sem instituição ficam no fim)
    turmas = (Turma.objects.filter(professor=request.user)
              .select_related('instituicao').prefetch_related('disciplinas__aulas', 'alunos_na_turma')
              .order_by(F('instituicao__nome').asc(nulls_last=True), 'nome'))
    return render(request, 'usuarios/dashboard_professor.html', {
        'turmas': turmas,
        'indicadores': indicadores,
    })


# --- Cadastro de usuários pelo administrador ---
@login_required
@user_passes_test(eh_administrador, login_url='login')
def cadastrar_usuario_admin(request):
    from .forms import CadastroUsuarioAdminForm
    if request.method == 'POST':
        form = CadastroUsuarioAdminForm(request.POST)
        if form.is_valid():
            novo = form.save()
            if novo.tipo_usuario == 'PROFESSOR':
                from acesso import services as liberacoes
                modalidade = form.cleaned_data.get('liberacao')
                if modalidade:
                    liberacoes.liberar(novo, modalidade, por=request.user, observacao='Liberado no cadastro')
                else:
                    liberacoes.obter(novo)
            messages.success(request, f"{novo.get_tipo_usuario_display()} cadastrado: {novo.get_full_name()} "
                                      f"(login: {novo.username}).")
            if request.POST.get('continuar'):
                return redirect('cadastrar_usuario_admin')
            if novo.tipo_usuario == 'PROFESSOR':
                return redirect('indicadores_professor', uuid=novo.uuid)
            return redirect('dashboard_indicadores')
    else:
        form = CadastroUsuarioAdminForm(initial={'tipo_usuario': request.GET.get('perfil', 'PROFESSOR')})
    recentes = CustomUser.objects.order_by('-date_joined')[:6]
    return render(request, 'usuarios/admin_cadastrar_usuario.html', {'form': form, 'recentes': recentes})
