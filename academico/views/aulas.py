# Path: views/aulas.py

# Módulo responsável pelo gerenciamento completo de aulas e recursos associados, incluindo CRUD de aulas, upload de mídias, controle de publicação, gestão de vídeos, PDFs e links (com opção de replicação em lote), reordenação de itens, geração automática de slides em PowerPoint, e registro de leitura pelos alunos.


import json
import uuid
import os
import io
import logging

from django.contrib.auth.decorators import user_passes_test
from ..permissoes import eh_professor_ou_staff
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.files.storage import default_storage
from django.core.files.images import get_image_dimensions
from django.http import JsonResponse, HttpResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.db import transaction
from django.views.decorators.http import require_POST

from academico.utils.gerador_slides import criar_apresentacao
from academico.models import (
    Disciplina, 
    Aula, 
    Video, 
    PDF, 
    LinkUtil, 
    Aluno, 
    AulaLida,
)
from usuarios.views import eh_professor
from ..permissoes import aula_do_professor, disciplina_do_professor, exigir_acesso_a_aula, exigir_disciplina_editavel

from ..forms import (
    AulaForm, 
    VideoFormSet, 
    PDFFormSet, 
    LinkUtilFormSet
)



# Configuração de Logger
logger = logging.getLogger(__name__)

# --- GESTÃO DE AULAS
# 1. Listagem de Aulas
@login_required
def gerenciar_aulas(request, disciplina_id):
    disciplina_do_professor(request, disciplina_id)  # só o professor dono (404 para os demais)
    # Fluxo estrito do PROFESSOR
    disciplina = get_object_or_404(Disciplina, pk=disciplina_id)
    # A lógica aqui pode ser focada apenas em EDITAR/CRIAR
    aulas = Aula.objects.filter(disciplina=disciplina).order_by('ordem')
    return render(request, 'academico/aulas/gerenciar_aulas.html', {'disciplina': disciplina, 'aulas': aulas})


# 2. Criação de Aula
@login_required
def criar_aula(request, disciplina_id):
    disciplina = get_object_or_404(Disciplina, pk=disciplina_id)
    if not (request.user == disciplina.professor or request.user.is_staff):
        raise PermissionDenied("Acesso negado.")
    exigir_disciplina_editavel(disciplina)   # disciplina concluída: reabrir antes
    
    if request.method == 'POST':
        form = AulaForm(request.POST)
        if form.is_valid():
            aula = form.save(commit=False)
            aula.disciplina = disciplina
            
            # Se não marcou como sempre_ultima, define temporariamente no fim
            if not aula.sempre_ultima:
                max_ordem = Aula.objects.filter(disciplina=disciplina).aggregate(models.Max('ordem'))['ordem__max'] or 0
                aula.ordem = max_ordem + 1
                
            aula.save()
            return redirect('menu_recursos', aula_id=aula.pk)
    else:
        form = AulaForm()
    return render(request, 'academico/aulas/criar_aula.html', {'form': form, 'disciplina': disciplina})


# 3. Excluir Aula
@login_required
@require_POST
def excluir_aula(request, pk):
    aula = aula_do_professor(request, pk, editar=True)
    disciplina_id = aula.disciplina.id
    aula.delete()
    return redirect('gerenciar_aulas', disciplina_id=disciplina_id)

# 4. Edição de Aula
@login_required
def editar_aula(request, pk):
    aula = get_object_or_404(Aula, pk=pk)
    
    # Validação de permissão
    if not (request.user == aula.disciplina.professor or request.user.is_staff):
        raise PermissionDenied("Sem permissão.")
    exigir_disciplina_editavel(aula.disciplina)   # disciplina concluída: reabrir antes

    if request.method == 'POST':
        form = AulaForm(request.POST, instance=aula)
        
        # DEBUG: O print abaixo mostrará no terminal se o Django está recebendo o conteúdo
        # print(f"Dados recebidos no POST: {request.POST.get('conteudo')}")
        
        if form.is_valid():
            form.save()
            return redirect('visualizar_aula', aula_id=aula.pk)
        else:
            # DEBUG: Se houver erro de validação, ele aparecerá no seu terminal
            print(f"Erros no formulário: {form.errors}")
            # Você pode enviar os erros para o template para depurar
            return render(request, 'academico/aulas/editar_aula.html', {
                'form': form, 
                'aula': aula,
                'erros': form.errors # Adicione isso no template para ver o erro na tela
            })
    else:
        form = AulaForm(instance=aula)
    
    return render(request, 'academico/aulas/editar_aula.html', {'form': form, 'aula': aula})


#4.1 - Inserir imagem na aula
@login_required
@require_POST
def upload_imagem_ajax(request):
    # Só professor/staff; o token CSRF é enviado pelos templates (X-CSRFToken)
    if not (request.user.is_staff or eh_professor(request.user)):
        raise PermissionDenied("Acesso negado.")
    if request.FILES.get('image'):
        file = request.FILES['image']
        extensao = os.path.splitext(file.name)[1].lower()
        if extensao not in ('.png', '.jpg', '.jpeg', '.gif', '.webp') or not get_image_dimensions(file)[0]:
            return JsonResponse({'error': 'Envie uma imagem PNG, JPG, GIF ou WEBP.'}, status=400)
        file.seek(0)
        # Nome aleatório: evita sobrescrever arquivos e caminhos/nomes enviados pelo usuário
        save_path = default_storage.save(os.path.join('aulas', f"{uuid.uuid4().hex}{extensao}"), file)
        # Retorna a URL pública da imagem
        image_url = default_storage.url(save_path)
        return JsonResponse({'url': image_url})
    return JsonResponse({'error': 'Falha no upload'}, status=400)

# 5. Visualizar Aula
@login_required
def visualizar_aula(request, aula_id):
    aula = get_object_or_404(Aula.objects.select_related('disciplina'), pk=aula_id)
    # Autor (professor dono/staff) vê tudo; aluno só se matriculado numa turma da disciplina e se publicada
    e_autor = exigir_acesso_a_aula(request, aula)

    # Apresentação = primeira aula da disciplina pela ordem (a mesma regra da barra lateral e da numeração)
    eh_apresentacao = aula.disciplina.aulas.values_list('pk', flat=True).first() == aula.pk
    ja_lida = False
    if not e_autor:
        aluno = Aluno.objects.filter(user=request.user).first()
        if aluno:
            if eh_apresentacao:
                # Sem botão nem contagem: abrir a apresentação já conta como lida
                AulaLida.objects.get_or_create(aluno=aluno, aula=aula)
                ja_lida = True
            else:
                ja_lida = AulaLida.objects.filter(aluno=aluno, aula=aula).exists()
                if not ja_lida:
                    # Início da leitura (o servidor também exige o tempo mínimo ao marcar como lida)
                    request.session[f'leitura_inicio_{aula.pk}'] = timezone.now().timestamp()

    # Anterior / próxima na ordem da barra de capítulos; o aluno só navega pelas aulas publicadas
    visiveis = aula.disciplina.aulas.all() if e_autor else aula.disciplina.aulas.filter(publicado=True)
    ids = list(visiveis.values_list('pk', flat=True))
    pos = ids.index(aula.pk) if aula.pk in ids else None
    vizinhas = Aula.objects.in_bulk([ids[i] for i in (pos - 1, pos + 1) if pos is not None and 0 <= i < len(ids)])
    aula_anterior = vizinhas.get(ids[pos - 1]) if pos else None
    proxima_aula = vizinhas.get(ids[pos + 1]) if pos is not None and pos + 1 < len(ids) else None

    return render(request, 'academico/aulas/visualizar_aula.html', {
        'aula': aula,
        'disciplina': aula.disciplina,
        'aula_anterior': aula_anterior,
        'proxima_aula': proxima_aula,
        'conteudo_html': aula.conteudo,
        'e_autor': e_autor,
        'eh_apresentacao': eh_apresentacao,
        'ja_lida': ja_lida,
        'tempo_leitura': TEMPO_MINIMO_LEITURA,
    })

# 5.1 Edição de Slides da aula
def _resposta_pptx(aula, conteudo):
    """Gera o .pptx no modelo visual da disciplina e devolve como download."""
    prs = criar_apresentacao(aula.titulo, conteudo, modelo=aula.disciplina.modelo_slides,
                             subtitulo=aula.disciplina.nome)
    buffer = io.BytesIO()
    prs.save(buffer)
    response = HttpResponse(
        buffer.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.presentationml.presentation'
    )
    response['Content-Disposition'] = f'attachment; filename="{aula.titulo}_slides.pptx"'
    return response


def _definir_modelo(disciplina, chave):
    """Grava o modelo como padrão da disciplina; devolve False se a chave não existe."""
    from academico.slides_modelos import MODELOS_SLIDES
    if chave not in MODELOS_SLIDES:
        return False
    if disciplina.modelo_slides != chave:
        disciplina.modelo_slides = chave
        disciplina.save(update_fields=['modelo_slides'])
    return True


@login_required
def editar_conteudo_slide(request, aula_id):
    aula = aula_do_professor(request, aula_id)
    disciplina = aula.disciplina

    if request.method == 'POST':
        # O modelo escolhido na página vira o padrão da disciplina (vale para todas as aulas dela).
        # Disciplina concluída: gera os slides no modelo escolhido, mas sem alterar o padrão salvo.
        chave = request.POST.get('modelo', '')
        if disciplina.concluida:
            from academico.slides_modelos import MODELOS_SLIDES
            if chave in MODELOS_SLIDES:
                disciplina.modelo_slides = chave   # só em memória, para este download
        else:
            _definir_modelo(disciplina, chave)
        # Gera com o conteúdo EDITADO na página, e não o da aula original
        return _resposta_pptx(aula, request.POST.get('conteudo_slide', ''))

    from academico.slides_modelos import MODELOS_SLIDES, modelo_slides
    return render(request, 'academico/aulas/editar_conteudo_slide.html', {
        'aula': aula,
        'modelos': MODELOS_SLIDES,
        'modelo_atual': disciplina.modelo_slides if disciplina.modelo_slides in MODELOS_SLIDES else 'classico',
        'modelo_atual_nome': modelo_slides(disciplina.modelo_slides)['nome'],
    })


@login_required
@require_POST
def previa_slides(request, aula_id):
    """Prévia dos slides: divide o texto com a MESMA regra do .pptx e converte cada corpo com o
    mesmo Markdown da aula (código com realce e números de linha, imagens, negrito...)."""
    aula_do_professor(request, aula_id)   # só o professor dono
    from academico.templatetags.markdown_extras import markdown_filter
    from academico.utils.gerador_slides import dividir_slides
    slides = [{'titulo': t, 'html': str(markdown_filter(corpo))}
              for t, corpo in dividir_slides(request.POST.get('conteudo', ''))]
    return JsonResponse({'slides': slides})


@login_required
@require_POST
def definir_modelo_slides(request, aula_id):
    """Salva (via fetch) o modelo visual escolhido como padrão da disciplina da aula."""
    aula = aula_do_professor(request, aula_id, editar=True)   # só o professor dono; disciplina aberta
    if not _definir_modelo(aula.disciplina, request.POST.get('modelo', '')):
        return JsonResponse({'erro': 'Modelo desconhecido.'}, status=400)
    from academico.slides_modelos import modelo_slides
    return JsonResponse({'modelo': aula.disciplina.modelo_slides,
                         'nome': modelo_slides(aula.disciplina.modelo_slides)['nome'],
                         'disciplina': aula.disciplina.nome})

# 6. Alternar Publicação
@login_required
@require_POST
def alternar_publicacao(request, aula_id):
    aula = aula_do_professor(request, aula_id, editar=True)  # só o professor dono (404 para os demais)
    aula.publicado = not aula.publicado
    aula.save(update_fields=['publicado'])
    messages.success(request, f"Aula “{aula.titulo}” {'publicada' if aula.publicado else 'ocultada dos alunos'}.")
    voltar = request.POST.get('next', '')
    if voltar and url_has_allowed_host_and_scheme(voltar, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(voltar)
    return redirect('gerenciar_aulas', disciplina_id=aula.disciplina.id)

# 6.1 Impressão editorial de um único capítulo (aula)
@login_required
def imprimir_aula(request, aula_id):
    """Só o capítulo atual, no estilo da apostila (sem capa nem sumário da disciplina).

    Mesmo acesso da visualização: autor/staff, ou aluno matriculado se a aula estiver publicada.
    """
    from ..exportacao import metadados_disciplina, modo_de_impressao, preparar_capitulos

    aula = get_object_or_404(Aula.objects.select_related('disciplina__professor'), pk=aula_id)
    exigir_acesso_a_aula(request, aula)
    disciplina = aula.disciplina
    aula = preparar_capitulos(disciplina, [aula])[0]
    return render(request, 'academico/impressao/capitulo.html', {
        'disciplina': disciplina,
        'aula': aula,
        'modo': modo_de_impressao(request),
        'imprimir_automatico': request.GET.get('imprimir') == '1',
        **metadados_disciplina(disciplina),
    })

# 7. Seletor de Disciplina
@login_required
@user_passes_test(eh_professor_ou_staff)
def selecionar_disciplina_para_aula(request):
    disciplinas = Disciplina.objects.filter(professor=request.user)
    if request.method == 'POST':
        return redirect('criar_aula', disciplina_id=request.POST.get('disciplina_id'))
    return render(request, 'academico/disciplinas/selecionar_disciplina.html', {'disciplinas': disciplinas})

# 7. Recursos
# -- 7.1 Menu de Recursos
@login_required
def menu_recursos(request, aula_id):
    aula = aula_do_professor(request, aula_id)
    return render(request, 'academico/recursos/menu_recursos.html', {'aula': aula})

# -- 7.1.1 Videos
@login_required
def gerenciar_videos(request, aula_id):
    aula = aula_do_professor(request, aula_id, editar=request.method == 'POST')   # ver é livre; salvar exige disciplina aberta
    
    if request.method == 'POST':
        formset = VideoFormSet(request.POST, instance=aula)
        if formset.is_valid():
            formset.save()
            messages.success(request, "Vídeos atualizados com sucesso!")
            return redirect('visualizar_aula', aula_id=aula.pk)
    else:
        formset = VideoFormSet(instance=aula)
        
    return render(request, 'academico/recursos/gerenciar_videos.html', {
        'aula': aula,
        'formset': formset
    })

# 7.1.1.2 - Listar vídeos da disciplina
@login_required
def listar_videos_disciplina(request, disciplina_id):
    disciplina = get_object_or_404(Disciplina, pk=disciplina_id)
    
    # Verifica se o usuário tem permissão (professor da disciplina ou aluno matriculado)
    user = request.user
    if user.tipo_usuario == 'PROFESSOR' and disciplina.professor != user and not user.is_staff:
        raise PermissionDenied("Você não tem acesso a esta disciplina.")
    elif user.tipo_usuario == 'ALUNO':
        from academico.models import Aluno
        aluno = get_object_or_404(Aluno, user=user)
        # Garante que o aluno está em alguma turma que possui esta disciplina
        if not disciplina.turmas.filter(alunos_na_turma=aluno).exists() and not user.is_staff:
            raise PermissionDenied("Você não está matriculado nas turmas desta disciplina.")
        from ..permissoes import exigir_conteudo_disponivel
        exigir_conteudo_disponivel(disciplina)

    # Busca todos os vídeos vinculados às aulas desta disciplina
    videos = Video.objects.filter(aula__disciplina=disciplina).select_related('aula').order_by('aula__ordem', 'id')

    return render(request, 'academico/recursos/listar_videos_disciplina.html', {
        'disciplina': disciplina,
        'videos': videos
    })

# -- 7.1.2 PDF
@login_required
def gerenciar_pdfs(request, aula_id):
    aula = aula_do_professor(request, aula_id, editar=request.method == 'POST')
    
    if request.method == 'POST':
        formset = PDFFormSet(request.POST, instance=aula)
        if formset.is_valid():
            # Salva os PDFs normalmente na aula atual
            formset.save()
            
            # Percorre os formulários do formset para verificar o checkbox customizado
            for i, form in enumerate(formset):
                if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                    repetir = request.POST.get(f'repetir_todas_aulas_{i}') == 'on'
                    
                    if repetir:
                        instance = form.instance
                        if instance and instance.pk:
                            # Busca todas as outras aulas da mesma disciplina
                            outras_aulas = Aula.objects.filter(disciplina=aula.disciplina).exclude(pk=aula.pk)
                            
                            for outra_aula in outras_aulas:
                                # Cria o mesmo PDF na outra aula se ele já não existir lá com o mesmo título e link
                                PDF.objects.get_or_create(
                                    aula=outra_aula,
                                    titulo=instance.titulo,
                                    link=instance.link
                                )

            messages.success(request, "Links de PDF atualizados com sucesso!")
            return redirect('visualizar_aula', aula_id=aula.pk)
    else:
        formset = PDFFormSet(instance=aula)
        
    return render(request, 'academico/recursos/gerenciar_pdfs.html', {
        'aula': aula,
        'formset': formset
    })

# -- 7.1.3 Links Úteis
@login_required
def gerenciar_links(request, aula_id):
    aula = aula_do_professor(request, aula_id, editar=request.method == 'POST')
    
    if request.method == 'POST':
        formset = LinkUtilFormSet(request.POST, instance=aula)
        if formset.is_valid():
            # Salva os links normalmente na aula atual
            links_salvos = formset.save()
            
            # Percorre os formulários do formset para verificar o checkbox customizado
            for i, form in enumerate(formset):
                # Se o formulário tiver dados válidos e foi marcado para repetir
                if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                    repetir = request.POST.get(f'repetir_todas_aulas_{i}') == 'on'
                    
                    if repetir:
                        # Pega o link que acabou de ser salvo ou criado neste form
                        instance = form.instance
                        if instance and instance.pk:
                            # Busca todas as outras aulas da mesma disciplina (exceto a atual)
                            outras_aulas = Aula.objects.filter(disciplina=aula.disciplina).exclude(pk=aula.pk)
                            
                            for outra_aula in outras_aulas:
                                # Cria o mesmo link util na outra aula se ele já não existir lá com a mesma URL e título
                                LinkUtil.objects.get_or_create(
                                    aula=outra_aula,
                                    titulo=instance.titulo,
                                    url=instance.url
                                )

            messages.success(request, "Links úteis atualizados com sucesso!")
            return redirect('visualizar_aula', aula_id=aula.pk)
    else:
        formset = LinkUtilFormSet(instance=aula)
        
    return render(request, 'academico/recursos/gerenciar_links.html', {
        'aula': aula,
        'formset': formset
    })


# Quiz 
@login_required
def verificar_quizzes_disciplina(request, disciplina_id):
    disciplina = disciplina_do_professor(request, disciplina_id)
    
    aulas_com_status = []
    for aula in disciplina.aulas.all():
        tem_quiz = aula.quizzes.exists()
        aulas_com_status.append({
            'aula': aula,
            'tem_quiz': tem_quiz
        })

    context = {
        'disciplina': disciplina,
        'aulas_com_status': aulas_com_status,
    }
    return render(request, 'academico/aulas/verificar_quizzes.html', context)


# --- Reordenação de Aulas ---

@login_required
def reordenar_aulas_template(request, pk):
    disciplina = disciplina_do_professor(request, pk, editar=True)
    aulas = disciplina.aulas.all().order_by('ordem')
    return render(request, 'academico/aulas/reordenar_aulas.html', {'disciplina': disciplina, 'aulas': aulas})

from django.db import transaction, models  # Adicione o ', models' aqui

def _voltar_para(request, padrao):
    """Redireciona para o 'next' enviado no POST (se for deste site) ou para o padrão."""
    voltar = request.POST.get('next', '')
    if voltar and url_has_allowed_host_and_scheme(voltar, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(voltar)
    return padrao


@login_required
@require_POST
def reordenar_aulas_salvar(request, pk):
    """Recebe a nova sequência das aulas (JSON) e grava 1, 2, 3...

    Aceita {"ordem": [{"id": <pk ou uuid>, "nova_ordem": n}, ...]} (página de reordenar) ou
    {"ordem": ["<uuid>", ...]} (página da disciplina). A lista precisa conter todas as aulas da
    disciplina. A aula marcada como "sempre última" continua no fim. Responde com a ordem final.
    """
    disciplina = disciplina_do_professor(request, pk, editar=True)
    try:
        itens = json.loads(request.body)['ordem']
        if itens and isinstance(itens[0], dict):
            itens = [i['id'] for i in sorted(itens, key=lambda i: int(i['nova_ordem']))]
        chaves = [str(i) for i in itens]
    except (ValueError, KeyError, TypeError):
        return JsonResponse({'status': 'error', 'message': 'Requisição inválida.'}, status=400)

    aulas = list(disciplina.aulas.all())
    por_chave = {}
    for aula in aulas:
        por_chave[str(aula.pk)] = aula
        por_chave[str(aula.uuid)] = aula
    sequencia = [por_chave.get(c) for c in chaves]
    if None in sequencia or len(set(a.pk for a in sequencia)) != len(aulas) or len(sequencia) != len(aulas):
        return JsonResponse({'status': 'error',
                             'message': 'A lista de aulas está desatualizada. Recarregue a página e tente de novo.'}, status=409)

    # A aula fixada como última fica sempre no fim
    sequencia.sort(key=lambda a: a.sempre_ultima)
    with transaction.atomic():
        # Afasta as ordens atuais para não violar o unique (disciplina, ordem) durante a troca
        disciplina.aulas.update(ordem=models.F('ordem') + 10000)
        for posicao, aula in enumerate(sequencia, start=1):
            Aula.objects.filter(pk=aula.pk).update(ordem=posicao)

    return JsonResponse({
        'status': 'success',
        'ordem': [str(a.uuid) for a in sequencia],
        'redirect_url': reverse('gerenciar_aulas', args=[disciplina.uuid]),
    })

@login_required
def reordenar_confirmacao(request, pk):
    # O template de confirmação nunca existiu; volta para a lista de aulas com uma mensagem.
    disciplina = disciplina_do_professor(request, pk)
    messages.success(request, "Ordem das aulas atualizada.")
    return redirect('gerenciar_aulas', disciplina_id=disciplina.pk)


# Tempo mínimo de leitura (segundos) antes de o aluno poder marcar a aula como lida
TEMPO_MINIMO_LEITURA = 300


@login_required
def marcar_aula_lida(request, aula_id):
    if request.method != 'POST':
        return JsonResponse({'status': 'erro', 'mensagem': 'Use POST.'}, status=405)
    aula = get_object_or_404(Aula.objects.select_related('disciplina'), pk=aula_id)
    aluno = get_object_or_404(Aluno, user=request.user)
    exigir_acesso_a_aula(request, aula)

    if not AulaLida.objects.filter(aluno=aluno, aula=aula).exists():
        # A página registrou na sessão quando a leitura começou; exige o tempo mínimo (com folga de rede)
        inicio = request.session.get(f'leitura_inicio_{aula.pk}')
        decorrido = timezone.now().timestamp() - inicio if inicio else 0
        if decorrido < TEMPO_MINIMO_LEITURA - 5:
            faltam = int(TEMPO_MINIMO_LEITURA - decorrido)
            return JsonResponse({'status': 'cedo', 'faltam': faltam,
                                 'mensagem': 'Ainda não deu o tempo mínimo de leitura.'}, status=400)

    AulaLida.objects.get_or_create(aluno=aluno, aula=aula)
    request.session.pop(f'leitura_inicio_{aula.pk}', None)
    return JsonResponse({'status': 'success'})


@login_required
def baixar_slides(request, aula_id):
    aula = get_object_or_404(Aula.objects.select_related('disciplina'), pk=aula_id)
    exigir_acesso_a_aula(request, aula)
    # Mesmo gerador e mesmo modelo visual (o padrão da disciplina) da página de customização
    return _resposta_pptx(aula, aula.conteudo)


@login_required
@require_POST
def alternar_sempre_ultima(request, aula_id):
    """Fixa (ou desafixa) a aula como a última da disciplina; só uma aula pode estar fixada."""
    aula = aula_do_professor(request, aula_id, editar=True)  # só o professor dono; disciplina aberta
    with transaction.atomic():
        if aula.sempre_ultima:
            aula.sempre_ultima = False
            aula.save(update_fields=['sempre_ultima'])
            messages.success(request, f"“{aula.titulo}” não está mais fixada como última aula.")
        else:
            aula.disciplina.aulas.exclude(pk=aula.pk).update(sempre_ultima=False)
            aula.sempre_ultima = True
            aula.save()  # o save() do modelo move a aula para o fim
            messages.success(request, f"“{aula.titulo}” fixada como última aula da disciplina.")
    return _voltar_para(request, redirect('gerenciar_aulas', disciplina_id=aula.disciplina.id))


@login_required
@user_passes_test(eh_professor)
def alternar_conclusao_edicao_aula(request, aula_id):
    aula = get_object_or_404(Aula, pk=aula_id, disciplina__professor=request.user)
    exigir_disciplina_editavel(aula.disciplina)
    # Inverte o status atual
    aula.edicao_concluida = not aula.edicao_concluida
    aula.save(update_fields=['edicao_concluida'])
    return redirect('detalhes_disciplina', pk=aula.disciplina.pk)