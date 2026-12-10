#path: usuarios/views.py
import json
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.views import LoginView
from django.core import serializers
from django.db.models import F
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.urls import reverse_lazy
from django.views.generic.edit import CreateView
from django.views.generic.base import TemplateView

from .forms import AlunoRegistrationForm, ProfessorRegistrationForm
from .models import CustomUser
from academico.models import AreaConhecimento, Disciplina, Instituicao, Turma, Aula
from indicadores.services import get_indicadores_professor

# --- Views de Perfil e Registro ---
@login_required
def perfil_usuario(request):
    return render(request, 'usuarios/perfil.html', {'user': request.user})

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
class CustomLoginView(LoginView):
    template_name = 'usuarios/login.html'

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

# --- Backup e Importação ---
@login_required
@user_passes_test(eh_professor, login_url='login')
def exportar_backup_professor(request):
    instituicoes = Instituicao.objects.filter(professor=request.user)
    turmas = Turma.objects.filter(professor=request.user)
    disciplinas = Disciplina.objects.filter(turmas__in=turmas).distinct()
    aulas = Aula.objects.filter(disciplina__in=disciplinas)

    backup_payload = {
        'instituicoes': serializers.serialize('python', instituicoes),
        'turmas': serializers.serialize('python', turmas),
        'disciplinas': serializers.serialize('python', disciplinas),
        'aulas': serializers.serialize('python', aulas),
    }

    response = JsonResponse(backup_payload, json_dumps_params={'ensure_ascii': False, 'indent': 4})
    response['Content-Disposition'] = f'attachment; filename="backup_{request.user.username}.json"'
    return response

@login_required
@user_passes_test(eh_professor, login_url='login')
def importar_backup_professor(request):
    if request.method == 'POST' and request.FILES.get('arquivo_backup'):
        try:
            dados = json.loads(request.FILES['arquivo_backup'].read().decode('utf-8'))
            
            inst_map, turma_map, disc_map = {}, {}, {}

            # 1. Instituições
            for item in dados.get('instituicoes', []):
                obj, _ = Instituicao.objects.get_or_create(nome=item['fields']['nome'], professor=request.user)
                inst_map[item['pk']] = obj

            # 2. Turmas (a instituição é opcional)
            for item in dados.get('turmas', []):
                inst = inst_map.get(item['fields'].get('instituicao'))
                obj, _ = Turma.objects.get_or_create(nome=item['fields']['nome'], professor=request.user,
                                                     defaults={'instituicao': inst})
                turma_map[item['pk']] = obj

            # 3. Disciplinas
            for item in dados.get('disciplinas', []):
                obj, _ = Disciplina.objects.get_or_create(nome=item['fields']['nome'])
                disc_map[item['pk']] = obj
                for t_pk in item['fields'].get('turmas', []):
                    if t_pk in turma_map: obj.turmas.add(turma_map[t_pk])

            # 4. Aulas
            for item in dados.get('aulas', []):
                disc = disc_map.get(item['fields']['disciplina'])
                if disc:
                    Aula.objects.get_or_create(
                        disciplina=disc, titulo=item['fields']['titulo'],
                        defaults={'conteudo': item['fields'].get('conteudo', '')}
                    )

            messages.success(request, 'Backup restaurado com sucesso!')
        except Exception as e:
            messages.error(request, f'Erro: {str(e)}')
    return redirect('dashboard_professor')