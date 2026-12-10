# Path: provas/views/gerenciamento.py
import hashlib
import random
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import user_passes_test
from django.contrib import messages

from academico.models import Disciplina
from questoes.models import Questao
from ..models import ProvaMestra, VersaoProva, ItemVersaoProva
from ..forms import ProvaMestraForm

def eh_professor(user):
    return user.is_authenticated and getattr(user, 'tipo_usuario', None) == 'PROFESSOR'


# ==========================================
# 1. LISTAR PROVAS
# ==========================================
@login_required
@user_passes_test(eh_professor)
def listar_provas(request):
    """Lista todas as provas mestras criadas pelo professor logado."""
    provas = ProvaMestra.objects.filter(criador=request.user).prefetch_related('versoes', 'disciplina')
    return render(request, 'provas/listar_provas.html', {
        'provas': provas
    })


# ==========================================
# 2. CRIAR PROVA E GERAR VARIANTES
# ==========================================
@login_required
@user_passes_test(eh_professor)
def criar_prova(request):
    """Cria a prova mestra com cabeçalho personalizado e gera as versões embaralhadas."""
    disciplinas = Disciplina.objects.filter(professor=request.user)
    questoes_disponiveis = Questao.objects.all().order_by('-data_criacao')

    if request.method == 'POST':
        form = ProvaMestraForm(request.POST, user=request.user)
        questoes_ids = request.POST.getlist('questoes_selecionadas')
        
        try:
            qtd_versoes = int(request.POST.get('quantidade_versoes', 2))
            qtd_versoes = max(1, min(qtd_versoes, 50))
        except (ValueError, TypeError):
            qtd_versoes = 2

        if form.is_valid() and questoes_ids:
            prova_mestra = form.save(commit=False)
            prova_mestra.criador = request.user
            prova_mestra.save()

            def gerar_nome_versao(n):
                nome = ""
                n += 1
                while n > 0:
                    n, remainder = divmod(n - 1, 26)
                    nome = chr(65 + remainder) + nome
                return f"Versão {nome}"

            for i in range(qtd_versoes):
                nome_versao = gerar_nome_versao(i)
                hash_str = hashlib.md5(f"{prova_mestra.id}-{nome_versao}-{random.random()}".encode()).hexdigest()[:16]

                versao = VersaoProva.objects.create(
                    prova_mestra=prova_mestra,
                    nome_versao=nome_versao,
                    codigo_hash=hash_str
                )

                questoes_versao = list(questoes_ids)
                random.shuffle(questoes_versao)

                for ordem_idx, q_id in enumerate(questoes_versao, start=1):
                    nota_str = request.POST.get(f'nota_questao_{q_id}', '1.0')
                    try:
                        nota_val = float(nota_str)
                    except ValueError:
                        nota_val = 1.0

                    ItemVersaoProva.objects.create(
                        versao_prova=versao,
                        questao_id=q_id,
                        ordem=ordem_idx,
                        nota=nota_val
                    )

            messages.success(request, f"Prova '{prova_mestra.titulo}' gerada com sucesso com {qtd_versoes} versão(ões)!")
            return redirect('listar_provas')
        else:
            messages.error(request, "Preencha os dados corretamente e selecione ao menos uma questão.")

    else:
        form = ProvaMestraForm(user=request.user)

    return render(request, 'provas/criar_prova.html', {
        'form': form,
        'disciplinas': disciplinas,
        'questoes_disponiveis': questoes_disponiveis,
    })


# ==========================================
# 3. DETALHE / IMPRESSÃO DE UMA VERSÃO ESPECÍFICA
# ==========================================
@login_required
@user_passes_test(eh_professor)
def detalhe_versao_prova(request, pk):
    """Exibe a prova impressa de uma versão específica."""
    versao = get_object_or_404(VersaoProva, pk=pk, prova_mestra__criador=request.user)
    itens = versao.itens.select_related('questao').order_by('ordem')
    
    return render(request, 'provas/detalhe_versao_prova.html', {
        'versao': versao,
        'prova_mestra': versao.prova_mestra,
        'itens': itens,
    })


# ==========================================
# 4. IMPRESSÃO EM LOTE (TODAS AS VERSÕES)
# ==========================================
@login_required
@user_passes_test(eh_professor)
def imprimir_todas_versoes(request, prova_pk):
    """Exibe todas as versões cadastradas de uma prova mestra para impressão em lote."""
    prova_mestra = get_object_or_404(ProvaMestra, pk=prova_pk, criador=request.user)
    versoes = prova_mestra.versoes.prefetch_related('itens__questao').all()
    
    return render(request, 'provas/imprimir_todas_versoes.html', {
        'prova_mestra': prova_mestra,
        'versoes': versoes,
    })


# ==========================================
# 5. IMPRESSÃO DO GABARITO OFICIAL
# ==========================================
@login_required
@user_passes_test(eh_professor)
def imprimir_gabarito(request, prova_pk):
    """Exibe o gabarito oficial com as respostas corretas de todas as versões."""
    prova_mestra = get_object_or_404(ProvaMestra, pk=prova_pk, criador=request.user)
    versoes = prova_mestra.versoes.prefetch_related('itens__questao').all()
    
    return render(request, 'provas/imprimir_gabarito.html', {
        'prova_mestra': prova_mestra,
        'versoes': versoes,
    })


# ==========================================
# 6. FOLHA DE RESPOSTAS GENÉRICA
# ==========================================
@login_required
@user_passes_test(eh_professor)
def folha_resposta_generica(request, prova_pk):
    """Exibe a folha de respostas genérica para preenchimento manual ou OCR."""
    prova_mestra = get_object_or_404(ProvaMestra, pk=prova_pk, criador=request.user)
    versoes = prova_mestra.versoes.all().order_by('nome_versao')
    primeira_versao = versoes.first()
    itens = primeira_versao.itens.select_related('questao') if primeira_versao else []
    
    return render(request, 'provas/folha_resposta_generica.html', {
        'prova_mestra': prova_mestra,
        'versoes': versoes,
        'itens': itens,
    })


# ==========================================
# 7. EXCLUIR PROVA MESTRA
# ==========================================
@login_required
@user_passes_test(eh_professor)
def excluir_prova(request, pk):
    """Exclui permanentemente a prova mestra e todas as suas versões associadas."""
    prova_mestra = get_object_or_404(ProvaMestra, pk=pk, criador=request.user)
    
    if request.method == 'POST':
        titulo = prova_mestra.titulo
        prova_mestra.delete()
        messages.success(request, f"A prova '{titulo}' e suas variantes foram excluídas com sucesso.")
        return redirect('listar_provas')
        
    return render(request, 'provas/confirmar_exclusao.html', {
        'prova_mestra': prova_mestra
    })


# ==========================================
# 8. DUPLICAR PROVA MESTRA
# ==========================================
@login_required
@user_passes_test(eh_professor)
def duplicar_prova(request, pk):
    """Cria uma cópia idêntica da prova mestra, gerando novas versões e mantendo as questões vinculadas."""
    prova_original = get_object_or_404(ProvaMestra, pk=pk, criador=request.user)
    
    if request.method == 'POST':
        nova_prova = ProvaMestra.objects.get(pk=pk)
        nova_prova.pk = None
        nova_prova.titulo = f"{prova_original.titulo} (Cópia)"
        nova_prova.codigo_prova = None
        nova_prova.save()
        
        for versao_orig in prova_original.versoes.all():
            hash_str = hashlib.md5(f"{nova_prova.id}-{versao_orig.nome_versao}-{random.random()}".encode()).hexdigest()[:16]
            
            nova_versao = VersaoProva.objects.create(
                prova_mestra=nova_prova,
                nome_versao=versao_orig.nome_versao,
                codigo_hash=hash_str
            )
            
            for item_orig in versao_orig.itens.all():
                ItemVersaoProva.objects.create(
                    versao_prova=nova_versao,
                    questao=item_orig.questao,
                    ordem=item_orig.ordem,
                    nota=item_orig.nota
                )
                
        messages.success(request, f"Prova duplicada com sucesso! Uma nova avaliação '{nova_prova.titulo}' foi criada.")
        return redirect('listar_provas')
        
    return redirect('listar_provas')


# ==========================================
# 9. EDITAR PROVA MESTRA
# ==========================================
@login_required
@user_passes_test(eh_professor)
def editar_prova(request, pk):
    """Permite editar as configurações, título e cabeçalho customizado da prova mestra."""
    prova_mestra = get_object_or_404(ProvaMestra, pk=pk, criador=request.user)
    disciplinas = Disciplina.objects.filter(professor=request.user)

    if request.method == 'POST':
        form = ProvaMestraForm(request.POST, instance=prova_mestra, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, f"A prova '{prova_mestra.titulo}' foi atualizada com sucesso!")
            return redirect('listar_provas')
        else:
            messages.error(request, "Corrija os erros abaixo para salvar as alterações.")
    else:
        form = ProvaMestraForm(instance=prova_mestra, user=request.user)

    return render(request, 'provas/editar_prova.html', {
        'form': form,
        'prova_mestra': prova_mestra,
        'disciplinas': disciplinas,
    })