# Path: core/limites.py
"""
Limite de tentativas (contra adivinhação por força bruta): login e código de turma.

Conta as falhas numa janela de tempo usando o cache do Django. O padrão (LocMemCache) guarda o
contador na memória de cada processo: com vários processos (gunicorn com workers), configure um
cache compartilhado (DatabaseCache ou Redis), senão cada processo conta separado. Ver LEMBRETES.
"""
from django.core.cache import cache

JANELA_SEGUNDOS = 15 * 60

LOGIN_POR_USUARIO = 5     # senhas erradas para a mesma conta
LOGIN_POR_IP = 20         # senhas erradas a partir do mesmo endereço (várias contas)
CODIGO_TURMA_POR_USUARIO = 10


def _chave(tipo, ident):
    return f"limite:{tipo}:{str(ident).lower()[:150]}"


def bloqueado(tipo, ident, maximo):
    return ident not in (None, '') and (cache.get(_chave(tipo, ident)) or 0) >= maximo


def registrar_falha(tipo, ident, janela=JANELA_SEGUNDOS):
    if ident in (None, ''):
        return
    chave = _chave(tipo, ident)
    cache.add(chave, 0, janela)     # começa a janela na primeira falha
    try:
        cache.incr(chave)
    except ValueError:              # expirou entre o add e o incr
        cache.set(chave, 1, janela)


def limpar(tipo, ident):
    cache.delete(_chave(tipo, ident))


def ip_do_pedido(request):
    """Endereço de quem fez o pedido. Atrás de um proxy (Nginx), o REMOTE_ADDR é o do proxy:
    nesse caso o servidor precisa repassar o IP real (ver LEMBRETES PARA O DEPLOY)."""
    return (request.META.get('REMOTE_ADDR') or '') if request is not None else ''
