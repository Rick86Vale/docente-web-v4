# Path: provas/views/celular.py
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import user_passes_test
from django.contrib import messages

from ..models import ProvaMestra
from ..forms import CorrecaoProvaForm
from ..correcao import calcular_correcao_prova

def eh_professor(user):
    return user.is_authenticated and getattr(user, 'tipo_usuario', None) == 'PROFESSOR'

@login_required
@user_passes_test(eh_professor)
def corrigir_prova_celular(request, prova_pk):
    """Recebe a foto da folha de respostas tirada pelo celular e processa a correção."""
    prova_mestra = get_object_or_404(ProvaMestra, pk=prova_pk, criador=request.user)

    if request.method == 'POST':
        form = CorrecaoProvaForm(request.POST, request.FILES)
        if form.is_valid():
            correcao = form.save(commit=False)
            nota_total = calcular_correcao_prova(correcao, prova_mestra)
            
            messages.success(request, f"Prova corrigida com sucesso! Nota obtida: <strong>{nota_total}</strong>")
            return redirect('listar_provas')
        else:
            messages.error(request, "Erro ao enviar o formulário. Verifique os campos.")
    else:
        form = CorrecaoProvaForm()

    return render(request, 'provas/corrigir_prova_celular.html', {
        'form': form,
        'prova_mestra': prova_mestra,
    })