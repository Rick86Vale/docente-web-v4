# Path: core/views.py
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render

# Textos da página "Estamos trabalhando nisto" por módulo
MODULOS_EM_CONSTRUCAO = {
    "provas": "O módulo de provas está sendo reconstruído para gerar e corrigir provas de um jeito melhor. "
              "Enquanto isso, você pode continuar usando o banco de questões e os questionários.",
    "mural": "O mural de avisos está sendo reformulado para reunir avisos e datas importantes das suas turmas "
             "em um só lugar. Enquanto isso, os avisos mais recentes continuam aparecendo na sua página inicial.",
}


@login_required
def em_construcao(request, modulo="provas"):
    """Aviso para módulos em reconstrução (provas, mural de avisos...)."""
    if modulo not in MODULOS_EM_CONSTRUCAO:
        raise Http404
    from usuarios.papeis import eh_administrador
    if eh_administrador(request.user):
        return redirect('index')   # provas e mural não fazem parte da área do administrador
    return render(request, "em_construcao.html", {"modulo": modulo, "texto": MODULOS_EM_CONSTRUCAO[modulo]})
