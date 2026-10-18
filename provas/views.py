# Path: provas/views.py
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from .models import ProvaMestra, VersaoProva, ItemVersaoProva
from .forms import ProvaMestraForm
from questoes.models import Questao
from academico.models import Disciplina
import random
import hashlib

def eh_professor(user):
    return user.is_authenticated and (user.is_staff or getattr(user, 'tipo_usuario', None) == 'PROFESSOR')


# ==========================================
# 1. LISTAR PROVAS
# ==========================================
@login_required
@user_passes_test(eh_professor)
def listar_provas(request):
    """Lista todas as provas mestras criadas pelo professor."""
    provas = ProvaMestra.objects.filter(criador=request.user).order_by('-data_criacao')
    return render(request, 'provas/listar_provas.html', {'provas': provas})


# ==========================================
# 2. CRIAR PROVA E GERAR VARIANTES
# ==========================================
@login_required
@user_passes_test(eh_professor)
def criar_prova(request):
    """Cria a prova mestra com cabeçalho personalizado e gera as versões embaralhadas."""
    disciplinas = Disciplina.objects.all()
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
# 3. IMPRESSÃO DA VERSÃO DA PROVA
# ==========================================
@login_required
@user_passes_test(eh_professor)
def detalhe_versao_prova(request, pk):
    """Exibe a versão específica da prova utilizando o cabeçalho configurado e instruções opcionais."""
    versao = get_object_or_404(VersaoProva, pk=pk, prova_mestra__criador=request.user)
    itens = versao.itens.select_related('questao', 'questao__disciplina')
    
    return render(request, 'provas/detalhe_versao_prova.html', {
        'versao': versao,
        'itens': itens,
    })

# ==========================================
# 4. IMPRESSÃO EM LOTE DE TODAS AS VERSÕES DA PROVA
# ==========================================
@login_required
@user_passes_test(eh_professor)
def imprimir_todas_versoes(request, prova_pk):
    """Exibe todas as versões de uma prova mestra em sequência para impressão em lote."""
    prova_mestra = get_object_or_404(ProvaMestra, pk=prova_pk, criador=request.user)
    versoes = prova_mestra.versoes.prefetch_related('itens__questao', 'itens__questao__alternativas', 'itens__questao__disciplina')
    
    return render(request, 'provas/imprimir_todas_versoes.html', {
        'prova_mestra': prova_mestra,
        'versoes': versoes,
    })

# ==========================================
# 5. IMPRESSÃO DO GABARITO DA PROVA
# ==========================================
@login_required
@user_passes_test(eh_professor)
def imprimir_gabarito(request, prova_pk):
    """Exibe o gabarito oficial de todas as versões de uma prova mestra para conferência ou impressão."""
    prova_mestra = get_object_or_404(ProvaMestra, pk=prova_pk, criador=request.user)
    versoes = prova_mestra.versoes.prefetch_related(
        'itens__questao', 
        'itens__questao__alternativas', 
        'itens__questao__disciplina'
    )
    
    return render(request, 'provas/imprimir_gabarito.html', {
        'prova_mestra': prova_mestra,
        'versoes': versoes,
    })

# ==========================================
# 6. IMPRESSÃO DA FOLHA DE RESPOSTAS GENÉRICA DO ALUNO
# ==========================================
@login_required
@user_passes_test(eh_professor)
def folha_resposta_generica(request, prova_pk):
    """Exibe uma folha de respostas genérica contendo os códigos de identificação das versões."""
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
# 8. DUPLICAR PROVA MESTRA (E SUAS VERSÕES/ITENS)
# ==========================================
@login_required
@user_passes_test(eh_professor)
def duplicar_prova(request, pk):
    """Cria uma cópia idêntica da prova mestra, gerando novas versões e mantendo as questões vinculadas."""
    prova_original = get_object_or_404(ProvaMestra, pk=pk, criador=request.user)
    
    if request.method == 'POST':
        # Clona a Prova Mestra alterando o título
        nova_prova = ProvaMestra.objects.get(pk=pk)
        nova_prova.pk = None  # Reseta o ID para criar um novo registro
        nova_prova.titulo = f"{prova_original.titulo} (Cópia)"
        nova_prova.codigo_prova = None  # Força a geração de um novo hash único no save()
        nova_prova.save()
        
        # Clona todas as versões e itens da prova original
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
    disciplinas = Disciplina.objects.all()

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