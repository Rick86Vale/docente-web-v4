# academico/middleware.py
from django.core.cache import cache
from django.utils import timezone

class ActiveUserMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            # Salva no cache que o usuário esteve ativo agora (válido por 5 minutos / 300 segundos)
            cache_key = f'last-seen-{request.user.id}'
            cache.set(cache_key, timezone.now(), 300)
            
        response = self.get_response(request)
        return response