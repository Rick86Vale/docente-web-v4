# Path: questoes/views.py
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from .models import Questao, Questionario
from .forms import QuestaoForm, AlternativaFormSet
from academico.models import Disciplina
from django.utils import timezone

def eh_professor(user):
    return user.is_authenticated and (user.is_staff or getattr(user, 'tipo_usuario', None) == 'PROFESSOR')

# 1. Listar Questões
@login_required
@user_passes_test(eh_professor)
def listar_questoes(request):
    # O professor vê apenas as questões criadas por ele
    questoes = Questao.objects.filter(criador=request.user).order_by('-data_criacao')
    return render(request, 'questoes/listar_questoes.html', {'questoes': questoes})

# 2. Criar Questão
@login_required
@user_passes_test(eh_professor)
def criar_questao(request):
    if request.method == 'POST':
        form = QuestaoForm(request.POST, user=request.user)
        if form.is_valid():
            questao = form.save(commit=False)
            questao.criador = request.user
            questao.save()
            
            formset = AlternativaFormSet(request.POST, instance=questao)
            if formset.is_valid():
                formset.save()
                
            messages.success(request, "Questão criada com sucesso!")
            return redirect('listar_questoes')
    else:
        form = QuestaoForm(user=request.user)
        formset = AlternativaFormSet()
        
    return render(request, 'questoes/form_questao.html', {'form': form, 'formset': formset})

# 3. Editar Questão
@login_required
@user_passes_test(eh_professor)
def editar_questao(request, pk):
    questao = get_object_or_404(Questao, pk=pk, criador=request.user)
    
    if request.method == 'POST':
        form = QuestaoForm(request.POST, instance=questao, user=request.user)
        formset = AlternativaFormSet(request.POST, instance=questao)
        if form.is_valid() and formset.is_valid():
            form.save()
            formset.save()
            messages.success(request, "Questão atualizada com sucesso!")
            return redirect('listar_questoes')
    else:
        form = QuestaoForm(instance=questao, user=request.user)
        formset = AlternativaFormSet(instance=questao)
        
    return render(request, 'questoes/form_questao.html', {'form': form, 'formset': formset, 'questao': questao})

# 4. Excluir Questão
@login_required
@user_passes_test(eh_professor)
def excluir_questao(request, pk):
    questao = get_object_or_404(Questao, pk=pk, criador=request.user)
    if request.method == 'POST':
        questao.delete()
        messages.success(request, "Questão excluída com sucesso!")
        return redirect('listar_questoes')
    return render(request, 'questoes/confirmar_exclusao_questao.html', {'questao': questao})

# 5. Criar Questionário
@login_required
@user_passes_test(eh_professor)
def criar_questionario(request):
    disciplinas = Disciplina.objects.all()
    questoes = []
    
    disciplina_id = request.GET.get('disciplina')
    tema = request.GET.get('tema', '').strip()
    subtema = request.GET.get('subtema', '').strip()

    if disciplina_id:
        questoes = Questao.objects.filter(disciplina_id=disciplina_id, criador=request.user)
        if tema:
            questoes = questoes.filter(tema__icontains=tema)
        if subtema:
            questoes = questoes.filter(subtema__icontains=subtema)

    if request.method == 'POST':
        titulo = request.POST.get('titulo')
        disciplina_id_post = request.POST.get('disciplina') 
        questoes_ids = request.POST.getlist('questoes_selecionadas')
        
        questionario = Questionario.objects.create(
            titulo=titulo,
            disciplina_id=disciplina_id_post if disciplina_id_post else None,
            criador=request.user
        )
        if questoes_ids:
            questionario.questoes.set(questoes_ids)
        
        messages.success(request, 'Questionário criado com sucesso!')
        return redirect('listar_questionarios')

    return render(request, 'questoes/criar_questionario.html', {
        'disciplinas': disciplinas,
        'questoes': questoes,
        'param_disciplina': disciplina_id,
        'param_tema': tema,
        'param_subtema': subtema,
    })

# 6. Listar Questionários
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

# 7. Detalhe e Configuração de Aplicação do Questionário
@login_required
@user_passes_test(eh_professor)
def detalhe_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    
    # Busca as turmas disponíveis que possuem essa disciplina vinculada
    from academico.models import Turma
    turmas = Turma.objects.all()
    if questionario.disciplina:
        turmas = turmas.filter(disciplinas=questionario.disciplina)

    if request.method == 'POST':
        data_inicio = request.POST.get('data_inicio')
        data_fim = request.POST.get('data_fim')
        turmas_ids = request.POST.getlist('turmas_selecionadas')
        
        # Atualiza os dados de vigência
        questionario.data_inicio = data_inicio if data_inicio else None
        questionario.data_fim = data_fim if data_fim else None
        
        if turmas_ids:
            questionario.turmas.set(turmas_ids)
        else:
            questionario.turmas.clear()
            
        questionario.save()

        # Processa os pesos/notas de cada questão
        for q in questionario.questoes.all():
            peso_str = request.POST.get(f'peso_{q.id}')
            if peso_str:
                try:
                    peso = float(peso_str)
                    # Caso utilize pesos personalizados por questão, salve aqui
                except ValueError:
                    pass

        messages.success(request, "Configurações e atribuições do questionário salvas com sucesso!")
        return redirect('detalhe_questionario', pk=questionario.pk)

    return render(request, 'questoes/detalhe_questionario.html', {
        'questionario': questionario,
        'turmas': turmas
    })

# 8. Excluir Questionário
@login_required
@user_passes_test(eh_professor)
def excluir_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    if request.method == 'POST':
        questionario.delete()
        messages.success(request, "Questionário excluído com sucesso!")
        return redirect('listar_questionarios')
    return render(request, 'questoes/confirmar_exclusao_questionario.html', {'questionario': questionario})

# 9. Gerenciar Questionários Atribuídos
@login_required
@user_passes_test(eh_professor)
def gerenciar_questionarios(request):
    # Filtra questionários criados pelo professor que possuem turmas ou datas definidas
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

# 10. Fechar/Encerrar Questionário Imediatamente
@login_required
@user_passes_test(eh_professor)
def fechar_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    if request.method == 'POST':
        # Define a data de término para agora, fechando o questionário imediatamente
        questionario.data_fim = timezone.now()
        questionario.save()
        messages.success(request, f"O questionário '{questionario.titulo}' foi encerrado com sucesso.")
    return redirect('listar_questionarios')