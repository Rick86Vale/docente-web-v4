# Path: questoes/views.py
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from .models import Questao, Questionario, Alternativa, TentativaQuestionario, RespostaQuestao
from .forms import QuestaoForm, AlternativaFormSet
from academico.models import Disciplina
from django.utils import timezone

import random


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
    disciplinas = Disciplina.objects.filter(professor=request.user)
    
    # Captura os parâmetros de filtro da URL (GET)
    param_disciplina = request.GET.get('disciplina', '')
    param_tema = request.GET.get('tema', '')
    param_subtema = request.GET.get('subtema', '')
    param_tipo = request.GET.get('tipo', '')
    
    questoes = []
    if param_disciplina:
        # Corrigido de 'professor' para 'criador'
        questoes = Questao.objects.filter(disciplina_id=param_disciplina, criador=request.user)
        
        if param_tema:
            questoes = questoes.filter(tema__icontains=param_tema)
        if param_subtema:
            questoes = questoes.filter(subtema__icontains=param_subtema)
        if param_tipo:
            questoes = questoes.filter(tipo=param_tipo)

    if request.method == 'POST':
        titulo = request.POST.get('titulo')
        disciplina_id = request.POST.get('disciplina')
        questoes_ids = request.POST.getlist('questoes_selecionadas')

        if not titulo or not disciplina_id:
            messages.error(request, "Preencha o título e selecione a disciplina.")
            return redirect('criar_questionario')

        if not questoes_ids:
            messages.error(request, "Você deve selecionar ao menos uma questão para o questionário.")
            return redirect('criar_questionario')

        # Cria o questionário
        questionario = Questionario.objects.create(
            titulo=titulo,
            disciplina_id=disciplina_id,
            criador=request.user
        )

        # Adiciona as questões selecionadas
        questionario.questoes.set(questoes_ids)

        messages.success(request, "Questionário criado com sucesso!")
        return redirect('listar_questionarios')

    return render(request, 'questoes/criar_questionario.html', {
        'disciplinas': disciplinas,
        'questoes': questoes,
        'param_disciplina': param_disciplina,
        'param_tema': param_tema,
        'param_subtema': param_subtema,
        'param_tipo': param_tipo,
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
    
    from academico.models import Turma
    turmas = Turma.objects.all()
    if questionario.disciplina:
        turmas = turmas.filter(disciplinas=questionario.disciplina)

    if request.method == 'POST':
        data_inicio = request.POST.get('data_inicio')
        data_fim = request.POST.get('data_fim')
        turmas_ids = request.POST.getlist('turmas_selecionadas')
        liberar_revisao = request.POST.get('liberar_revisao') == 'on' # Captura o checkbox
        
        questionario.data_inicio = data_inicio if data_inicio else None
        questionario.data_fim = data_fim if data_fim else None
        questionario.liberar_revisao = liberar_revisao
        
        if turmas_ids:
            questionario.turmas.set(turmas_ids)
        else:
            questionario.turmas.clear()
            
        questionario.save()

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


#----------------------
# QUESTIONÁRIO PARA ALUNO
#----------------------

# Helper para verificar se é aluno
def eh_aluno(user):
    return user.is_authenticated and getattr(user, 'tipo_usuario', None) == 'ALUNO'

# 11. Listar Questionários para o Aluno
@login_required
@user_passes_test(eh_aluno)
def listar_questionarios_aluno(request):
    from academico.models import Turma, Aluno
    
    perfil_aluno = Aluno.objects.filter(user=request.user).first()
    turmas_aluno = perfil_aluno.turmas.all() if perfil_aluno else []

    questionarios = Questionario.objects.filter(turmas__in=turmas_aluno).distinct().order_by('-data_criacao')
    
    # Busca as tentativas finalizadas do aluno
    tentativas = TentativaQuestionario.objects.filter(aluno=request.user, finalizado=True)
    tentativas_dict = {t.questionario_id: t for t in tentativas}

    # Atrela a tentativa e calcula a nota máxima (ex: total de questões ou escala de 10)
    for q in questionarios:
        q.tentativa_aluno = tentativas_dict.get(q.pk)
        q.total_questoes = q.questoes.count()
        # Se a nota máxima padrão é baseada em 10 pontos proporcionais:
        # q.nota_maxima = 10.0
        # Ou se preferir o valor total baseado na quantidade de questões:
        q.nota_maxima = float(q.total_questoes) * 2.5 if q.total_questoes > 0 else 10.0 # Ajuste o multiplicador se necessário, ou use q.total_questoes

    return render(request, 'questoes/aluno_listar_questionarios.html', {
        'questionarios': questionarios,
    })

# 12. Responder Questionário (Aluno)
@login_required
@user_passes_test(eh_aluno)
def responder_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk)
    
    # Verifica se já existe uma tentativa finalizada
    tentativa_finalizada = TentativaQuestionario.objects.filter(
        questionario=questionario, 
        aluno=request.user, 
        finalizado=True
    ).first()
    
    if tentativa_finalizada:
        messages.warning(request, "Você já finalizou este questionário.")
        return redirect('listar_questionarios_aluno')

    # Busca ou cria a tentativa em andamento
    tentativa, criado = TentativaQuestionario.objects.get_or_create(
        questionario=questionario,
        aluno=request.user,
        finalizado=False,
        defaults={'tentativas_iniciadas': 1}
    )

    if not criado:
        if request.method == 'GET':
            tentativa.tentativas_iniciadas += 1
            tentativa.save()

    if tentativa.tentativas_iniciadas > 2:
        messages.error(request, "Você excedeu o limite de 2 acessos sem finalizar este questionário e foi bloqueado.")
        return redirect('listar_questionarios_aluno')

    # EMBARALHAMENTO: Pega as questões e embaralha para este acesso
    questoes_list = list(questionario.questoes.all())
    random.shuffle(questoes_list)

    # Embaralha as alternativas de cada questão de múltipla escolha / certo e errado
    for q in questoes_list:
        if q.tipo != 'DISSERTATIVA':
            alternativas_list = list(q.alternativas.all())
            random.shuffle(alternativas_list)
            q.alternativas_embaralhadas = alternativas_list

    if request.method == 'POST':
        acertos = 0
        total_questoes = len(questoes_list)
        
        # Captura o total de vezes que o aluno trocou de aba
        total_infracoes_abas = int(request.POST.get('total_infracoes_abas', 0))
        
        tentativa.respostas.all().delete()

        for q in questoes_list:
            if q.tipo == 'DISSERTATIVA':
                texto_resp = request.POST.get(f'dissertativa_{q.id}')
                RespostaQuestao.objects.create(
                    tentativa=tentativa,
                    questao=q,
                    resposta_dissertativa=texto_resp,
                    correta=False
                )
            else:
                alt_id = request.POST.get(f'questao_{q.id}')
                if alt_id:
                    alternativa = get_object_or_404(Alternativa, pk=alt_id)
                    correta = alternativa.correta
                    if correta:
                        acertos += 1
                    RespostaQuestao.objects.create(
                        tentativa=tentativa,
                        questao=q,
                        alternativa_escolhida=alternativa,
                        correta=correta
                    )
                else:
                    RespostaQuestao.objects.create(
                        tentativa=tentativa,
                        questao=q,
                        correta=False
                    )

        # Calcula a nota base proporcional a 10.0
        nota_base = (acertos / total_questoes) * 10 if total_questoes > 0 else 0
        
        # Aplica o desconto de 0.2 por infração de troca de aba
        desconto = total_infracoes_abas * 0.2
        nota_final = max(0.0, nota_base - desconto)

        tentativa.nota_obtida = nota_final
        tentativa.finalizado = True
        tentativa.save()

        if total_infracoes_abas > 0:
            messages.warning(request, f"Questionário enviado! Nota base: {nota_base:.1f} | Desconto por sair da aba ({total_infracoes_abas}x): -{desconto:.1f} | Nota Final: {nota_final:.1f}")
        else:
            messages.success(request, "Questionário enviado com sucesso!")

        return redirect('revisar_questionario', pk=questionario.pk)

    return render(request, 'questoes/aluno_responder_questionario.html', {
        'questionario': questionario,
        'questoes_embaralhadas': questoes_list,
        'tentativas_restantes': 2 - tentativa.tentativas_iniciadas,
    })

# 13. Revisar Questionário Respondido (Aluno)
@login_required
@user_passes_test(eh_aluno)
def revisar_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk)
    
    tentativa = get_object_or_404(
        TentativaQuestionario, 
        questionario=questionario, 
        aluno=request.user, 
        finalizado=True
    )
    
    # TRAVA: Se o professor não liberou a revisão, bloqueia o acesso
    if not questionario.liberar_revisao:
        messages.warning(request, "A revisão deste questionário ainda não foi liberada pelo professor.")
        return redirect('listar_questionarios_aluno')
    
    respostas_dict = {r.questao_id: r for r in tentativa.respostas.all()}
    
    questoes_com_respostas = []
    for q in questionario.questoes.all():
        alternativa_correta = q.alternativas.filter(correta=True).first() if q.tipo != 'DISSERTATIVA' else None
        questoes_com_respostas.append({
            'questao': q,
            'resposta': respostas_dict.get(q.pk),
            'alternativa_correta': alternativa_correta
        })

    return render(request, 'questoes/aluno_revisar_questionario.html', {
        'questionario': questionario,
        'tentativa': tentativa,
        'questoes_com_respostas': questoes_com_respostas,
    })

# 14. Relatório de Notas do Questionário por Turma (Professor)
@login_required
@user_passes_test(eh_professor)
def notas_questionario(request, pk):
    questionario = get_object_or_404(Questionario, pk=pk, criador=request.user)
    turmas = questionario.turmas.all()
    
    # Busca TODAS as tentativas (finalizadas ou em andamento/bloqueadas)
    tentativas = TentativaQuestionario.objects.filter(questionario=questionario)
    tentativas_por_aluno = {t.aluno_id: t for t in tentativas}

    dados_turmas = []
    for turma in turmas:
        alunos_turma = turma.alunos_na_turma.all()
        alunos_com_notas = []
        for aluno_obj in alunos_turma:
            user_aluno = aluno_obj.user
            tentativa = tentativas_por_aluno.get(user_aluno.id)
            
            status = "Não respondido"
            if tentativa:
                if tentativa.finalizado:
                    status = "Respondido"
                elif tentativa.tentativas_iniciadas > 2:
                    status = "Bloqueado"
                else:
                    status = "Em andamento"

            alunos_com_notas.append({
                'aluno': aluno_obj,
                'tentativa': tentativa,
                'status': status,
                'tentativas_iniciadas': tentativa.tentativas_iniciadas if tentativa else 0,
                'nota': tentativa.nota_obtida if tentativa and tentativa.finalizado else None
            })
        dados_turmas.append({
            'turma': turma,
            'alunos': alunos_com_notas
        })

    return render(request, 'questoes/notas_questionario.html', {
        'questionario': questionario,
        'dados_turmas': dados_turmas,
    })

#15. Liberar nova tentativa
@login_required
@user_passes_test(eh_professor)
def liberar_tentativa_aluno(request, questionario_pk, aluno_user_id):
    questionario = get_object_or_404(Questionario, pk=questionario_pk, criador=request.user)
    
    # Busca a tentativa do aluno para este questionário
    tentativa = TentativaQuestionario.objects.filter(
        questionario=questionario, 
        aluno_id=aluno_user_id
    ).first()

    if tentativa:
        # Reseta os acessos e permite refazer/entrar novamente
        tentativa.tentativas_iniciadas = 0
        tentativa.finalizado = False
        tentativa.save()
        messages.success(request, f"Tentativa liberada com sucesso para o aluno!")
    else:
        messages.warning(request, "Nenhuma tentativa encontrada para este aluno.")

    return redirect('notas_questionario', pk=questionario.pk)