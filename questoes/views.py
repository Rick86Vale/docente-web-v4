# Path: questoes/views.py
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from .models import Questao, Questionario
from .forms import QuestaoForm, AlternativaFormSet
from academico.models import Disciplina

def eh_professor(user):
    return user.is_authenticated and (user.is_staff or getattr(user, 'tipo_usuario', None) == 'PROFESSOR')

@login_required
@user_passes_test(eh_professor)
def listar_questoes(request):
    # O professor vê apenas as questões criadas por ele
    questoes = Questao.objects.filter(criador=request.user).order_by('-data_criacao')
    return render(request, 'questoes/listar_questoes.html', {'questoes': questoes})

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

@login_required
@user_passes_test(eh_professor)
def excluir_questao(request, pk):
    questao = get_object_or_404(Questao, pk=pk, criador=request.user)
    if request.method == 'POST':
        questao.delete()
        messages.success(request, "Questão excluída com sucesso!")
        return redirect('listar_questoes')
    return render(request, 'questoes/confirmar_exclusao_questao.html', {'questao': questao})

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
        # ATENÇÃO: Verifique se no seu form HTML existe um select ou input com name="disciplina"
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

@login_required
@user_passes_test(eh_professor)
def detalhe_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    return render(request, 'questoes/detalhe_questionario.html', {'questionario': questionario})

@login_required
@user_passes_test(eh_professor)
def excluir_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    if request.method == 'POST':
        questionario.delete()
        messages.success(request, "Questionário excluído com sucesso!")
        return redirect('listar_questionarios')
    return render(request, 'questoes/confirmar_exclusao_questionario.html', {'questionario': questionario})