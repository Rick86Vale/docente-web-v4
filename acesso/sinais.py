# acesso/sinais.py
"""A cada login, guarda na sessão o aviso de acesso (8 dias ou menos) para a próxima página mostrar."""
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver


@receiver(user_logged_in, dispatch_uid='acesso_aviso_login')
def preparar_aviso_login(sender, request, user, **kwargs):
    if request is None or not hasattr(request, 'session'):
        return
    from .services import aviso_login
    aviso = aviso_login(user)
    if aviso:
        request.session['aviso_acesso'] = aviso
    else:
        request.session.pop('aviso_acesso', None)
