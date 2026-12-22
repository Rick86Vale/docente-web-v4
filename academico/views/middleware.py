# academico/middleware.py
from django.core.cache import cache
from django.utils import timezone
from django.contrib.auth import logout

class ActiveUserMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            # 1. Controle de Inatividade (ex: 15 minutos = 900 segundos)
            cache_key_inativo = f'last-seen-{request.user.id}'
            ultimo_acceso = cache.get(cache_key_inativo)
            agora = timezone.now()
            
            tempo_limite_inatividade = 900 # segundos
            
            if ultimo_acceso:
                # Calcula a diferença de tempo desde o último request
                diferenca = (agora - ultimo_acceso).total_seconds()
                if diferenca > tempo_limite_inatividade:
                    logout(request)
                    return self.get_response(request)
            
            # Atualiza o carimbo de tempo da atividade atual
            cache.set(cache_key_inativo, agora, 300)

            # 2. Trava de Sessão Única / Mudança de Senha
            # O Django armazena um hash da senha na session. Se a senha mudar ou 
            # se invalidarmos a sessão em outro login, o hash do banco difere da sessão.
            session_hash = request.session.get('_auth_user_hash')
            if session_hash and session_hash != request.user.get_session_auth_hash():
                logout(request)
                return self.get_response(request)

        response = self.get_response(request)
        return response

class DisciplinaConcluidaMiddleware:
    """Converte DisciplinaConcluida (academico.permissoes) numa resposta amigável: em requisições
    fetch/JSON responde 423 com a mensagem; nas demais, mostra um aviso e volta para os detalhes
    da disciplina, onde o professor pode reabri-la com a senha."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        from django.contrib import messages
        from django.http import JsonResponse
        from django.shortcuts import redirect
        from academico.permissoes import DisciplinaConcluida
        if not isinstance(exception, DisciplinaConcluida):
            return None
        texto = (f"A disciplina “{exception.disciplina.nome}” está concluída e o conteúdo está protegido "
                 "contra alterações. Para editar, reabra a disciplina com a sua senha.")
        quer_json = ('application/json' in request.headers.get('Accept', '')
                     or 'application/json' in request.headers.get('Content-Type', '')
                     or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
                     or request.headers.get('X-CSRFToken'))
        if quer_json:
            return JsonResponse({'status': 'error', 'erro': texto, 'message': texto}, status=423)
        messages.warning(request, texto)
        return redirect('detalhes_disciplina', pk=exception.disciplina.uuid)
