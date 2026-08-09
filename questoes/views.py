# Path: questoes/views.py
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from .models import Questao
from .forms import QuestaoForm, AlternativaFormSet
from usuarios.views import eh_professor

def professor_required(user):
    return user.is_authenticated and (user.is_staff or eh_professor(user))

@login_required
@user_passes_test(professor_required)
def listar_questoes(request):
    # O professor vê apenas as questões criadas por ele
    questoes = Questao.objects.filter(criador=request.user).order_by('-data_criacao')
    return render(request, 'questoes/listar_questoes.html', {'questoes': questoes})

@login_required
@user_passes_test(professor_required)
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
@user_passes_test(professor_required)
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
@user_passes_test(professor_required)
def excluir_questao(request, pk):
    questao = get_object_or_404(Questao, pk=pk, criador=request.user)
    if request.method == 'POST':
        questao.delete()
        messages.success(request, "Questão excluída com sucesso!")
        return redirect('listar_questoes')
    return render(request, 'questoes/confirmar_exclusao_questao.html', {'questao': questao})