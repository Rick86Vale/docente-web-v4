from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.http import Http404, JsonResponse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.text import slugify
from django.views.decorators.http import require_POST
import markdown

from ..home import tutoriais_visiveis_para
from ..models import Tutorial
from ..forms import TutorialForm
from usuarios.views import eh_professor

# Restrição unificada: Permite acesso se for Professor ou Staff/Admin
def eh_professor_ou_admin(user):
    # Nome mantido por compatibilidade: tutoriais (e o guia de Markdown) são só do professor
    return user.is_authenticated and eh_professor(user)


def _sem_administrador(view):
    """Tutoriais ficam fora da área do administrador (menu focado em gestão e cadastros)."""
    from functools import wraps
    from usuarios.papeis import eh_administrador

    @wraps(view)
    def envolvida(request, *args, **kwargs):
        if eh_administrador(request.user):
            messages.info(request, "Tutoriais não fazem parte da área do administrador.")
            return redirect('index')
        return view(request, *args, **kwargs)
    return envolvida


def _tutorial_do_autor(request, pk):
    """Tutorial que o usuário pode gerenciar (editar, liberar, excluir): o autor ou a administração.
    Para os demais responde 404, sem revelar que o tutorial existe."""
    tutorial = get_object_or_404(Tutorial, pk=pk)
    if tutorial.professor_id != request.user.pk:
        raise Http404("Tutorial não encontrado.")
    return tutorial


def _slug_unico(titulo, excluir_pk=None):
    base = slugify(titulo)[:40] or "tutorial"
    slug, n = base, 2
    while Tutorial.objects.filter(slug=slug).exclude(pk=excluir_pk).exists():
        slug, n = f"{base}-{n}", n + 1
    return slug


def _destino_seguro(request, padrao):
    destino = request.POST.get("next") or request.GET.get("next")
    if destino and url_has_allowed_host_and_scheme(destino, {request.get_host()}, request.is_secure()):
        return destino
    return padrao


@login_required
@user_passes_test(eh_professor_ou_admin)
def criar_tutorial(request):
    if request.method == 'POST':
        form = TutorialForm(request.POST, request.FILES)
        if form.is_valid():
            tutorial = form.save(commit=False)
            tutorial.professor = request.user
            tutorial.slug = _slug_unico(tutorial.titulo)
            tutorial.save()
            messages.success(request, "Tutorial criado! Agora escreva o conteúdo em Markdown."
                             + ("" if tutorial.liberado else " Ele está como rascunho: só você o vê até liberar."))
            return redirect('editar_conteudo_tutorial', pk=tutorial.pk)
    else:
        form = TutorialForm()
    return render(request, 'academico/tutoriais/criar_tutorial.html', {'form': form})


@login_required
@user_passes_test(eh_professor_ou_admin)
def editar_tutorial(request, pk):
    tutorial = _tutorial_do_autor(request, pk)
    if request.method == 'POST':
        form = TutorialForm(request.POST, request.FILES, instance=tutorial)
        if form.is_valid():
            form.save()
            messages.success(request, "Informações do tutorial atualizadas.")
            return redirect('detalhe_tutorial', pk=tutorial.pk)
    else:
        form = TutorialForm(instance=tutorial)
    return render(request, 'academico/tutoriais/editar_tutorial.html', {'form': form, 'tutorial': tutorial})


@login_required
@user_passes_test(eh_professor_ou_admin)
def excluir_tutorial(request, pk):
    """GET mostra a página de confirmação; POST exclui."""
    tutorial = _tutorial_do_autor(request, pk)
    if request.method == 'POST':
        titulo = tutorial.titulo
        tutorial.delete()
        messages.success(request, f"Tutorial \"{titulo}\" excluído.")
        return redirect('listar_tutoriais')
    return render(request, 'academico/tutoriais/excluir_tutorial.html', {'tutorial': tutorial})


@login_required
@user_passes_test(eh_professor_ou_admin)
@require_POST
def alternar_liberacao_tutorial(request, pk):
    """Liberar/ocultar o tutorial para os alunos. Responde JSON para o botão (fetch) e
    redireciona quando enviado como formulário comum (sem JavaScript)."""
    tutorial = _tutorial_do_autor(request, pk)
    tutorial.liberado = not tutorial.liberado
    tutorial.save(update_fields=['liberado', 'data_atualizacao'])
    texto = ("Tutorial liberado para os alunos das suas turmas." if tutorial.liberado
             else "Tutorial ocultado: agora só você o vê.")
    if request.headers.get('x-requested-with') == 'fetch':
        return JsonResponse({'liberado': tutorial.liberado, 'mensagem': texto})
    messages.success(request, texto)
    return redirect(_destino_seguro(request, 'listar_tutoriais'))


@login_required
@user_passes_test(eh_professor_ou_admin)
def editar_conteudo_tutorial(request, pk):
    tutorial = _tutorial_do_autor(request, pk)
    if request.method == 'POST':
        tutorial.titulo = request.POST.get('titulo') or tutorial.titulo
        tutorial.conteudo = request.POST.get('conteudo', '')
        tutorial.save()
        messages.success(request, "Conteúdo do tutorial atualizado com sucesso!")
        return redirect('detalhe_tutorial', pk=tutorial.pk)
    return render(request, 'academico/tutoriais/editar_conteudo_tutorial.html', {'tutorial': tutorial})


@login_required
@_sem_administrador
def listar_tutoriais(request):
    tutoriais = (tutoriais_visiveis_para(request.user)
                 .select_related('professor').order_by('-data_criacao'))
    gestor = eh_professor(request.user)
    return render(request, 'academico/tutoriais/listar_tutoriais.html', {
        'tutoriais': tutoriais,
        'gestor': gestor,
        'total_liberados': sum(1 for t in tutoriais if t.liberado) if gestor else None,
    })


@login_required
@_sem_administrador
def detalhe_tutorial(request, pk):
    # Mesma regra da lista: rascunho ou tutorial de professor de fora das turmas do aluno → 404
    tutorial = get_object_or_404(tutoriais_visiveis_para(request.user), pk=pk)
    e_autor = tutorial.professor_id == request.user.pk
    from academico.sanitizacao import limpar_html
    conteudo_html = limpar_html(markdown.markdown(tutorial.conteudo or "", extensions=['fenced_code', 'codehilite']))
    return render(request, 'academico/tutoriais/detalhe_tutorial.html', {
        'tutorial': tutorial,
        'conteudo_html': conteudo_html,
        'e_autor': e_autor,
    })


@login_required
@user_passes_test(eh_professor_ou_admin)
def guia_markdown(request):
    """Tutorial fixo com os principais comandos de Markdown (somente professores/administração).
    Os exemplos são renderizados no template com o mesmo filtro das aulas."""
    from ..guia_markdown import RESUMO, SECOES
    return render(request, 'academico/tutoriais/guia_markdown.html', {
        'resumo': RESUMO,
        'secoes': SECOES,
    })
