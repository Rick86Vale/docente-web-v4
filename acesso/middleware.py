# acesso/middleware.py
from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse

from usuarios.papeis import eh_administrador
from .excecoes import ConteudoSuspenso
from . import services

# Endereços que o professor sem liberação ainda pode abrir
ROTAS_LIVRES = ('acesso_bloqueado', 'logout', 'login', 'perfil', 'password_change', 'password_change_done')


def _quer_json(request):
    return (request.headers.get('x-requested-with') == 'XMLHttpRequest'
            or 'application/json' in request.headers.get('accept', '')
            or request.content_type == 'application/json')


class LiberacaoMiddleware:
    """1) Professor sem liberação (ou com prazo vencido) só vê a tela de acesso bloqueado.
       2) No modo teste, o primeiro acesso real inicia a contagem dos 15 dias.
       3) Converte ConteudoSuspenso (aluno de professor impedido há mais de 90 dias) numa página clara."""

    def __init__(self, get_response):
        self.get_response = get_response
        self._livres = None

    def livres(self):
        if self._livres is None:
            self._livres = tuple(reverse(n) for n in ROTAS_LIVRES) + tuple(
                p for p in (settings.STATIC_URL, settings.MEDIA_URL) if p)
        return self._livres

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if user and user.is_authenticated and user.tipo_usuario == 'PROFESSOR' and not eh_administrador(user):
            caminho = request.path_info
            if not any(caminho.startswith(p) for p in self.livres()):
                lib = services.registrar_uso(user)
                if not lib.liberado():
                    if _quer_json(request):
                        return JsonResponse({'status': 'erro', 'mensagem': 'Seu acesso ao Docente Web não está liberado.'},
                                            status=403)
                    return redirect('acesso_bloqueado')
        return self.get_response(request)

    def process_exception(self, request, exception):
        if not isinstance(exception, ConteudoSuspenso):
            return None
        if _quer_json(request) or request.method == 'POST':
            return JsonResponse({'status': 'erro', 'mensagem': 'O conteúdo deste professor está temporariamente indisponível.'},
                                status=403)
        prof = exception.professor
        return render(request, 'acesso/conteudo_suspenso.html', {
            'professor_nome': (prof.get_full_name() or prof.username) if prof else '',
            'disciplina': exception.disciplina,
        }, status=403)
